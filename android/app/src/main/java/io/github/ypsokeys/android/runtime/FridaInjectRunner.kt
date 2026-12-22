package io.github.ypsokeys.android.runtime

import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.Process as AndroidProcess
import io.github.ypsokeys.android.domain.ErrorCode
import io.github.ypsokeys.android.domain.ExtractionRunner
import io.github.ypsokeys.android.domain.ExtractionStage
import io.github.ypsokeys.android.domain.PreflightStatus
import io.github.ypsokeys.android.domain.RecoveryJournalStore
import io.github.ypsokeys.android.domain.RecoveryRecord
import io.github.ypsokeys.android.domain.RecoveryResult
import io.github.ypsokeys.android.domain.Session
import io.github.ypsokeys.android.domain.SessionCodec
import io.github.ypsokeys.android.domain.SourceProfile
import io.github.ypsokeys.android.domain.YpsoException
import io.github.ypsokeys.android.domain.toCanonicalJson
import java.io.BufferedReader
import java.io.IOException
import java.io.InputStreamReader
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * Self-service on-device [ExtractionRunner] backed by a checksum-pinned `frida-inject` 17.32.1
 * binary and the shared `agent.js` script.
 *
 * Security and reliability invariants:
 * - Writes the recovery journal before mutating Bluetooth or spawning the source app.
 * - Tracks and stops only our own `frida-inject` child PID after verifying `/proc/<pid>/cmdline`.
 * - Stops `frida-inject` gracefully (`SIGTERM` -> wait -> `SIGKILL`), resumes any stopped untraced
 *   `zygote`/`zygote64`, then force-stops the source app, verifies preferences are unchanged, and
 *   restores Bluetooth.
 * - Never puts keys on command lines, in logs, or in exception messages.
 */
class FridaInjectRunner(
    private val context: Context,
    private val shell: RootShell,
    private val journalStore: RecoveryJournalStore,
    private val binaryManager: FridaBinaryManager = FridaBinaryManager(context),
) : ExtractionRunner {

    private val cancelled = AtomicBoolean(false)
    private val activeProcess = AtomicReference<Process?>(null)

    override suspend fun checkPreflight(
        profile: SourceProfile,
        availableProfiles: List<SourceProfile>,
        onStage: (ExtractionStage) -> Unit,
    ): PreflightStatus = withContext(Dispatchers.IO) {
        val isArm64 = Build.SUPPORTED_ABIS.any { it == "arm64-v8a" }
        val isMainUser = AndroidProcess.myUid() / PER_USER_RANGE == 0
        val helperReady = binaryManager.hasBundledAssets()
        val installedProfileIds = buildSet {
            for (candidate in availableProfiles) {
                if (isPackageInstalled(candidate.packageName)) {
                    add(candidate.id)
                }
            }
            if (isPackageInstalled(profile.packageName)) {
                add(profile.id)
            }
        }
        val sourceAppInstalled = profile.id in installedProfileIds
        val aapsInstalled = isPackageInstalled(AAPS_PACKAGE)
        val pendingRecovery = journalStore.exists()

        safeStage(onStage, ExtractionStage.WAITING_FOR_ROOT)
        val hasRoot = shell.detect() != null

        PreflightStatus(
            isArm64 = isArm64,
            isMainUser = isMainUser,
            hasElevatedAccess = hasRoot,
            helperReady = helperReady,
            sourceAppInstalled = sourceAppInstalled,
            aapsInstalled = aapsInstalled,
            pendingRecovery = pendingRecovery,
            installedProfileIds = installedProfileIds,
        )
    }

    override suspend fun recover(
        onStage: (ExtractionStage) -> Unit,
    ): RecoveryResult = withContext(Dispatchers.IO) {
        val record = journalStore.read()
            ?: return@withContext RecoveryResult(
                recovered = false,
                sourceAppStopped = false,
                bluetoothRestored = false,
            )

        safeStage(onStage, ExtractionStage.WAITING_FOR_ROOT)
        if (shell.detect() == null) {
            throw YpsoException(ErrorCode.ROOT_REQUIRED)
        }

        safeStage(onStage, ExtractionStage.CLEANING_UP)
        var failed = false
        var stopped = false

        // 1. Stop only our tracked frida-inject PID first so it cannot keep spawning or hooking zygote.
        record.helperPid?.let { pid ->
            try {
                stopHelperPid(pid, record.helperPath)
            } catch (_: YpsoException) {
                failed = true
            }
        }

        // 2. If frida-inject died mid-spawn, resume any zygote left in State: T with TracerPid: 0.
        try {
            resumeStoppedZygotes()
        } catch (_: YpsoException) {
            failed = true
        }

        // 3. Force-stop source app and confirm no process remains.
        try {
            forceStopPackage(record.packageName)
            stopped = true
        } catch (_: YpsoException) {
            failed = true
        }

        // 4. Restore Bluetooth only once the source app is confirmed stopped.
        if (stopped) {
            try {
                setBluetooth(record.bluetoothWasOn)
            } catch (_: YpsoException) {
                failed = true
            }
        }

        if (failed) {
            throw YpsoException(ErrorCode.CLEANUP_FAILED)
        }
        journalStore.clear()
        RecoveryResult(
            recovered = true,
            sourceAppStopped = true,
            bluetoothRestored = record.bluetoothWasOn,
        )
    }

    override suspend fun extract(
        profile: SourceProfile,
        expectedMac: String?,
        onStage: (ExtractionStage) -> Unit,
    ): Session = withContext(Dispatchers.IO) {
        cancelled.set(false)
        if (journalStore.exists()) {
            throw YpsoException(ErrorCode.RECOVERY_REQUIRED)
        }

        val normalizedExpectedMac = expectedMac?.let { SessionCodec.parseMacAddress(it) }
        val pkg = ShellQuoting.requirePackageName(profile.packageName)

        safeStage(onStage, ExtractionStage.WAITING_FOR_ROOT)
        if (shell.detect() == null) {
            throw YpsoException(ErrorCode.ROOT_REQUIRED)
        }
        checkCancelled()

        safeStage(onStage, ExtractionStage.CHECKING_SOURCE)
        if (Build.SUPPORTED_ABIS.none { it == "arm64-v8a" }) {
            throw YpsoException(ErrorCode.UNSUPPORTED_ABI)
        }
        if (AndroidProcess.myUid() / PER_USER_RANGE != 0) {
            throw YpsoException(ErrorCode.ANDROID_USER)
        }
        if (!isPackageInstalled(pkg)) {
            throw YpsoException(ErrorCode.APP_MISSING)
        }
        checkCancelled()

        val helper = binaryManager.ensureInstalled(shell)
        checkCancelled()

        val btWasOn = isBluetoothOn()
        var trackedPid: Int? = null
        var originalDigest: String? = null
        var cleanupFailed = false
        var preferencesChanged = false
        var runProfile = profile
        var pstoreHash: String? = null

        // Persist the recovery journal BEFORE mutating app state or Bluetooth.
        var record = RecoveryRecord(
            packageName = pkg,
            helperPath = helper.binaryPath,
            bluetoothWasOn = btWasOn,
            helperPid = null,
        )
        journalStore.write(record)

        val rawExtraction = try {
            safeStage(onStage, ExtractionStage.STOPPING_APP)
            forceStopPackage(pkg)
            if (runProfile.isCamAps) {
                val resolved = resolveCamApsPstore(pkg, normalizedExpectedMac)
                runProfile = runProfile.copy(
                    preferences = resolved.preferencesName,
                    preferencesPath = resolved.preferencesPath,
                )
                pstoreHash = resolved.pstoreHash
            }
            originalDigest = preferenceDigest(runProfile)
            checkCancelled()

            safeStage(onStage, ExtractionStage.BLUETOOTH_OFF)
            setBluetooth(false)
            checkCancelled()

            safeStage(onStage, ExtractionStage.STARTING_HELPER)
            // Parameters carry ONLY the non-secret profile metadata, never any key.
            val compactProfile = kotlinx.serialization.json.Json
                .parseToJsonElement(runProfile.toCanonicalJson())
                .toString()
            val paramsJson = "{\"ypso_keys_auto\":true,\"config\":$compactProfile}"
            val command = buildString {
                append("echo PID=\$\$; exec ")
                append(ShellQuoting.quote(helper.binaryPath))
                append(" -f ")
                append(ShellQuoting.quote(pkg))
                append(" -s ")
                append(ShellQuoting.quote(helper.agentPath))
                append(" -P ")
                append(ShellQuoting.quote(paramsJson))
            }

            val process = shell.startStreaming(command)
            activeProcess.set(process)
            try {
                readExtractionFromProcess(
                    process = process,
                    onPid = { pid ->
                        trackedPid = pid
                        record = record.copy(helperPid = pid)
                        journalStore.write(record)
                        safeStage(onStage, ExtractionStage.READING_KEY)
                    },
                )
            } finally {
                activeProcess.compareAndSet(process, null)
            }
        } finally {
            // Cleanup always runs in full and is never cancelled.
            safeStage(onStage, ExtractionStage.CLEANING_UP)

            trackedPid?.let { pid ->
                try {
                    stopHelperPid(pid, helper.binaryPath)
                } catch (_: YpsoException) {
                    cleanupFailed = true
                }
            }

            activeProcess.getAndSet(null)?.let { proc ->
                try {
                    if (proc.isAlive) proc.destroyForcibly()
                } catch (_: Exception) {
                    // Best effort.
                }
            }

            try {
                resumeStoppedZygotes()
            } catch (_: YpsoException) {
                cleanupFailed = true
            }

            var stopped = false
            try {
                forceStopPackage(pkg)
                stopped = true
            } catch (_: YpsoException) {
                cleanupFailed = true
            }

            if (stopped && originalDigest != null) {
                try {
                    preferencesChanged = preferenceDigest(runProfile) != originalDigest
                } catch (_: YpsoException) {
                    cleanupFailed = true
                }
            }

            if (stopped && btWasOn) {
                try {
                    setBluetooth(true)
                } catch (_: YpsoException) {
                    cleanupFailed = true
                }
            }

            if (cleanupFailed) {
                throw YpsoException(ErrorCode.CLEANUP_FAILED)
            }
            journalStore.clear()
            if (preferencesChanged) {
                throw YpsoException(ErrorCode.PREFERENCES_CHANGED)
            }
        }

        val enrichedRaw = if (pstoreHash != null) {
            rawExtraction.copy(pstoreHash = pstoreHash)
        } else {
            rawExtraction
        }
        SessionCodec.normalize(
            raw = enrichedRaw,
            profile = profile,
            expectedMac = normalizedExpectedMac,
        )
    }

    override fun cancel() {
        cancelled.set(true)
        activeProcess.get()?.let { proc ->
            try {
                proc.destroy()
            } catch (_: Exception) {
                // Cleanup in finally will handle tracked PID.
            }
        }
    }

    private sealed interface ReadOutcome {
        data class Message(val value: InjectMessage) : ReadOutcome
        data class Failed(val error: YpsoException) : ReadOutcome
    }

    private fun readExtractionFromProcess(
        process: Process,
        onPid: (Int) -> Unit,
    ): io.github.ypsokeys.android.domain.RawExtraction {
        val outcomeRef = AtomicReference<ReadOutcome?>(null)
        val pidReported = AtomicBoolean(false)

        val readerThread = Thread {
            try {
                BufferedReader(InputStreamReader(process.inputStream, Charsets.UTF_8)).use { reader ->
                    var line = reader.readLine()
                    while (line != null) {
                        if (!pidReported.get()) {
                            val pid = FridaInjectParser.parsePidLine(line)
                            if (pid != null && pidReported.compareAndSet(false, true)) {
                                onPid(pid)
                                line = reader.readLine()
                                continue
                            }
                        }
                        val message = FridaInjectParser.parseInjectLine(line)
                        if (message != null) {
                            outcomeRef.compareAndSet(null, ReadOutcome.Message(message))
                            break
                        }
                        line = reader.readLine()
                    }
                }
            } catch (error: YpsoException) {
                outcomeRef.compareAndSet(null, ReadOutcome.Failed(error))
            } catch (_: IOException) {
                // Process closed stdout (e.g. cancelled or terminated).
            }
        }.apply {
            isDaemon = true
            name = "ypso-inject-stdout"
            start()
        }

        fun unwrap(outcome: ReadOutcome): io.github.ypsokeys.android.domain.RawExtraction =
            when (outcome) {
                is ReadOutcome.Failed -> throw outcome.error
                is ReadOutcome.Message -> when (val msg = outcome.value) {
                    is InjectMessage.Success -> msg.raw
                    is InjectMessage.Failure -> throw YpsoException(
                        ErrorCode.CAPTURE_FAILED,
                        msg.detailCode,
                    )
                }
            }

        val deadlineNanos = System.nanoTime() + TimeUnit.SECONDS.toNanos(EXTRACTION_TIMEOUT_SECONDS)
        while (true) {
            outcomeRef.get()?.let { return unwrap(it) }
            if (cancelled.get()) {
                throw YpsoException(ErrorCode.CANCELLED)
            }
            if (System.nanoTime() > deadlineNanos) {
                throw YpsoException(ErrorCode.CAPTURE_TIMEOUT)
            }
            if (!readerThread.isAlive && !process.isAlive) {
                break
            }
            try {
                Thread.sleep(100)
            } catch (_: InterruptedException) {
                Thread.currentThread().interrupt()
                throw YpsoException(ErrorCode.INTERRUPTED)
            }
        }

        outcomeRef.get()?.let { return unwrap(it) }
        if (cancelled.get()) throw YpsoException(ErrorCode.CANCELLED)
        throw YpsoException(ErrorCode.CAPTURE_FAILED)
    }

    private fun stopHelperPid(pid: Int, expectedExecutable: String) {
        val cmdline = shell.exec("cat /proc/$pid/cmdline 2>/dev/null || true")
        if (cmdline.isEmpty()) return
        val executable = FridaInjectParser.parseCmdlineExecutable(cmdline) ?: return
        if (executable != expectedExecutable) {
            throw YpsoException(ErrorCode.SERVER_IDENTITY)
        }
        // Always try SIGTERM first so frida-inject detaches cleanly from zygote.
        shell.exec("kill $pid 2>/dev/null || true")
        val gracefulDeadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(4)
        while (System.nanoTime() < gracefulDeadline) {
            val still = shell.exec("cat /proc/$pid/cmdline 2>/dev/null || true")
            if (still.all { it == 0.toByte() }) return
            sleepQuietly(100)
        }
        shell.exec("kill -9 $pid 2>/dev/null || true")
        val forceDeadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(2)
        while (System.nanoTime() < forceDeadline) {
            val still = shell.exec("cat /proc/$pid/cmdline 2>/dev/null || true")
            if (still.all { it == 0.toByte() }) return
            sleepQuietly(100)
        }
        throw YpsoException(ErrorCode.SERVER_STOP)
    }

    private fun resumeStoppedZygotes() {
        for (name in ZYGOTE_NAMES) {
            val pidsText = shell.exec("pidof $name 2>/dev/null || true").toString(Charsets.UTF_8)
            for (token in pidsText.trim().split(Regex("\\s+"))) {
                val pid = token.toIntOrNull() ?: continue
                if (pid < 2) continue
                val status = shell.exec("cat /proc/$pid/status 2>/dev/null || true")
                    .toString(Charsets.UTF_8)
                if (FridaInjectParser.isStoppedUntracedProcess(status)) {
                    shell.exec("kill -CONT $pid 2>/dev/null || true")
                }
            }
        }
    }

    private fun forceStopPackage(packageName: String) {
        val qPkg = ShellQuoting.quote(ShellQuoting.requirePackageName(packageName))
        shell.exec("am force-stop --user 0 $qPkg")
        var pids = shell.exec("pidof $qPkg 2>/dev/null || true").toString(Charsets.UTF_8).trim()
        if (pids.isNotEmpty()) {
            sleepQuietly(250)
            shell.exec("am force-stop --user 0 $qPkg")
            pids = shell.exec("pidof $qPkg 2>/dev/null || true").toString(Charsets.UTF_8).trim()
        }
        if (pids.isNotEmpty()) {
            throw YpsoException(ErrorCode.APP_NOT_STOPPED)
        }
    }

    private fun appDataDir(packageName: String): String {
        val qPkg = ShellQuoting.quote(ShellQuoting.requirePackageName(packageName))
        val dumpsys = shell.exec("dumpsys package $qPkg").toString(Charsets.UTF_8)
        return FridaInjectParser.parseDataDir(dumpsys)
    }

    private fun resolveCamApsPstore(packageName: String, expectedMac: String?): ResolvedPstore {
        val dataDir = appDataDir(packageName)
        val prefsDir = ShellQuoting.requireAbsolutePath("$dataDir/shared_prefs")
        val listing = shell.exec("ls -1 ${ShellQuoting.quote(prefsDir)} 2>/dev/null || true")
            .toString(Charsets.UTF_8)
        return FridaInjectParser.resolveCamApsPstore(listing, expectedMac)
    }

    private fun preferenceDigest(profile: SourceProfile): String {
        val dataDir = appDataDir(profile.packageName)
        val prefsPath = ShellQuoting.requireAbsolutePath("$dataDir/${profile.preferencesPath}")
        val out = shell.exec("sha256sum ${ShellQuoting.quote(prefsPath)}").toString(Charsets.UTF_8)
        return FridaInjectParser.parseSha256Sum(out, ErrorCode.PREFERENCE_DIGEST)
    }

    private fun isBluetoothOn(): Boolean {
        val status = shell.exec("dumpsys bluetooth_manager").toString(Charsets.UTF_8)
        FridaInjectParser.parseBluetoothState(status)?.let { return it }
        val setting = shell.exec("settings get global bluetooth_on").toString(Charsets.UTF_8).trim()
        return when (setting) {
            "1" -> true
            "0" -> false
            else -> throw YpsoException(ErrorCode.BLUETOOTH_STATE)
        }
    }

    private fun setBluetooth(enabled: Boolean) {
        val verb = if (enabled) "enable" else "disable"
        try {
            shell.exec("svc bluetooth $verb")
        } catch (_: YpsoException) {
            shell.exec("cmd bluetooth_manager $verb")
        }
        val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(15)
        while (System.nanoTime() < deadline) {
            try {
                if (isBluetoothOn() == enabled) return
            } catch (_: YpsoException) {
                // Transitional state while adapter toggles.
            }
            sleepQuietly(250)
        }
        throw YpsoException(ErrorCode.BLUETOOTH_STATE)
    }

    private fun isPackageInstalled(packageName: String): Boolean = try {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            context.packageManager.getPackageInfo(
                packageName,
                PackageManager.PackageInfoFlags.of(0),
            )
        } else {
            @Suppress("DEPRECATION")
            context.packageManager.getPackageInfo(packageName, 0)
        }
        true
    } catch (_: PackageManager.NameNotFoundException) {
        false
    }

    private fun checkCancelled() {
        if (cancelled.get()) throw YpsoException(ErrorCode.CANCELLED)
    }

    private fun safeStage(onStage: (ExtractionStage) -> Unit, stage: ExtractionStage) {
        try {
            onStage(stage)
        } catch (_: Exception) {
            // A UI callback failure must never abort extraction or skip cleanup.
        }
    }

    private fun sleepQuietly(ms: Long) {
        try {
            Thread.sleep(ms)
        } catch (_: InterruptedException) {
            // Cleanup must still continue; do not swallow permanently if outside cleanup.
        }
    }

    companion object {
        const val AAPS_PACKAGE = "info.nightscout.androidaps"
        private const val PER_USER_RANGE = 100_000
        private const val EXTRACTION_TIMEOUT_SECONDS = 35L
        private val ZYGOTE_NAMES = listOf("zygote64", "zygote")
    }
}
