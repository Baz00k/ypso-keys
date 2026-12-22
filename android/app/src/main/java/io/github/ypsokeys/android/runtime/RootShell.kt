package io.github.ypsokeys.android.runtime

import io.github.ypsokeys.android.domain.ErrorCode
import io.github.ypsokeys.android.domain.YpsoException
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.util.concurrent.TimeUnit

enum class SuMode {
    /**
     * Global mount namespace (`su --mount-master -c COMMAND`): supported by Magisk, KernelSU and
     * APatch. Required on Android 11+ so an app-spawned root shell can see other apps' data dirs
     * under `/data/user/0/<pkg>` instead of inheriting the caller's isolated mount namespace.
     */
    MOUNT_MASTER_DASH_C,

    /** Magisk 31+ explicit global mount namespace (`su -t 0 -c COMMAND`). */
    TARGET_ZERO_DASH_C,

    /** Standard `su -c COMMAND` (LineageOS su, SuperSU, and older implementations). */
    DASH_C,

    /** AOSP/emulator su accepting `su 0 sh -c COMMAND`. */
    UID_ZERO_SH,
}

data class SuFlavor(val binary: String, val mode: SuMode) {
    fun buildArgs(command: String): List<String> = when (mode) {
        SuMode.MOUNT_MASTER_DASH_C -> listOf(binary, "--mount-master", "-c", command)
        SuMode.TARGET_ZERO_DASH_C -> listOf(binary, "-t", "0", "-c", command)
        SuMode.DASH_C -> listOf(binary, "-c", command)
        SuMode.UID_ZERO_SH -> listOf(binary, "0", "sh", "-c", command)
    }
}

interface RootShell {
    fun detect(): SuFlavor?

    fun exec(command: String, stdin: ByteArray? = null, timeoutMs: Long = 15_000): ByteArray

    fun startStreaming(command: String): Process
}

/**
 * Executes privileged commands via whichever `su` binary and invocation style the phone supports.
 * Prefers the global mount namespace so `/data/user/0/<pkg>` is visible from an app process.
 * Never includes stdout, stderr, or command arguments in exceptions.
 */
class AndroidRootShell : RootShell {
    @Volatile
    private var cachedFlavor: SuFlavor? = null

    private sealed interface ProbeOutcome {
        data object Granted : ProbeOutcome
        data object Denied : ProbeOutcome
        data object Unsupported : ProbeOutcome
        data object Missing : ProbeOutcome
    }

    override fun detect(): SuFlavor? {
        cachedFlavor?.let { flavor ->
            when (probeFlavor(flavor)) {
                ProbeOutcome.Granted -> return flavor
                ProbeOutcome.Denied -> {
                    cachedFlavor = null
                    return null
                }
                else -> cachedFlavor = null
            }
        }
        for (binary in resolveCandidateBinaries()) {
            for (mode in SuMode.entries) {
                val flavor = SuFlavor(binary, mode)
                when (probeFlavor(flavor)) {
                    ProbeOutcome.Granted -> {
                        cachedFlavor = flavor
                        return flavor
                    }
                    ProbeOutcome.Denied -> return null
                    ProbeOutcome.Missing -> break
                    ProbeOutcome.Unsupported -> continue
                }
            }
        }
        return null
    }

    override fun exec(command: String, stdin: ByteArray?, timeoutMs: Long): ByteArray {
        val flavor = cachedFlavor ?: detect() ?: throw YpsoException(ErrorCode.ROOT_REQUIRED)
        return runFlavor(flavor, command, stdin, timeoutMs)
    }

    override fun startStreaming(command: String): Process {
        val flavor = cachedFlavor ?: detect() ?: throw YpsoException(ErrorCode.ROOT_REQUIRED)
        val process = try {
            ProcessBuilder(flavor.buildArgs(command))
                .redirectErrorStream(false)
                .start()
        } catch (_: IOException) {
            throw YpsoException(ErrorCode.COMMAND_FAILED)
        }
        // Drain stderr on a daemon thread so full buffers never stall the child, and discard it.
        Thread {
            try {
                process.errorStream.use { stream ->
                    val sink = ByteArray(1024)
                    while (stream.read(sink) != -1) {
                        // Intentionally discarded; never log stderr.
                    }
                }
            } catch (_: IOException) {
                // Process ended.
            }
        }.apply {
            isDaemon = true
            name = "ypso-su-stderr-drain"
            start()
        }
        return process
    }

    private fun resolveCandidateBinaries(): List<String> {
        val pathDirs = System.getenv("PATH")
            ?.split(':')
            ?.filter { it.isNotBlank() }
            .orEmpty()
        val seenCanonical = LinkedHashSet<String>()
        val result = ArrayList<String>()

        fun addIfExecutable(file: File) {
            if (!file.exists()) return
            val canonical = try {
                file.canonicalPath
            } catch (_: IOException) {
                file.absolutePath
            }
            if (seenCanonical.add(canonical)) {
                result.add(file.absolutePath)
            }
        }

        for (dir in pathDirs) {
            addIfExecutable(File(dir, "su"))
        }
        for (path in FALLBACK_BINARIES) {
            addIfExecutable(File(path))
        }
        if (result.isEmpty()) {
            result.add("su")
        }
        return result
    }

    private fun probeFlavor(flavor: SuFlavor): ProbeOutcome {
        val process = try {
            ProcessBuilder(flavor.buildArgs("id -u")).start()
        } catch (_: IOException) {
            return ProbeOutcome.Missing
        }
        val stdout = ByteArrayOutputStream()
        val outReader = Thread {
            try {
                process.inputStream.use { input ->
                    val buf = ByteArray(1024)
                    var read = input.read(buf)
                    while (read != -1) {
                        if (stdout.size() + read <= 4096) {
                            stdout.write(buf, 0, read)
                        }
                        read = input.read(buf)
                    }
                }
            } catch (_: IOException) {
                // Stream closed.
            }
        }.apply { isDaemon = true; start() }

        val errDrainer = Thread {
            try {
                process.errorStream.use { input ->
                    val buf = ByteArray(1024)
                    while (input.read(buf) != -1) {
                        // Discard stderr.
                    }
                }
            } catch (_: IOException) {
                // Stream closed.
            }
        }.apply { isDaemon = true; start() }

        return try {
            try {
                process.outputStream.close()
            } catch (_: IOException) {
                // Ignore.
            }
            val exited = process.waitFor(PROBE_TIMEOUT_MS, TimeUnit.MILLISECONDS)
            if (!exited) {
                process.destroyForcibly()
                process.waitFor(1, TimeUnit.SECONDS)
                return ProbeOutcome.Denied
            }
            outReader.join(1_000)
            errDrainer.join(1_000)
            val exitCode = process.exitValue()
            if (exitCode == 0 && stdout.toByteArray().toString(Charsets.UTF_8).trim() == "0") {
                ProbeOutcome.Granted
            } else if (exitCode == EXIT_EACCES) {
                ProbeOutcome.Denied
            } else {
                ProbeOutcome.Unsupported
            }
        } catch (_: InterruptedException) {
            process.destroyForcibly()
            Thread.currentThread().interrupt()
            ProbeOutcome.Denied
        } finally {
            if (process.isAlive) {
                process.destroyForcibly()
            }
        }
    }

    private fun runFlavor(
        flavor: SuFlavor,
        command: String,
        stdin: ByteArray?,
        timeoutMs: Long,
    ): ByteArray {
        val process = try {
            ProcessBuilder(flavor.buildArgs(command)).start()
        } catch (_: IOException) {
            throw YpsoException(ErrorCode.COMMAND_FAILED)
        }
        val stdout = ByteArrayOutputStream()
        val outReader = Thread {
            try {
                process.inputStream.use { input ->
                    val buf = ByteArray(4096)
                    var read = input.read(buf)
                    while (read != -1) {
                        if (stdout.size() + read <= MAX_OUTPUT_BYTES) {
                            stdout.write(buf, 0, read)
                        }
                        read = input.read(buf)
                    }
                }
            } catch (_: IOException) {
                // Stream closed.
            }
        }.apply { isDaemon = true; start() }

        val errDrainer = Thread {
            try {
                process.errorStream.use { input ->
                    val buf = ByteArray(1024)
                    while (input.read(buf) != -1) {
                        // Discard stderr.
                    }
                }
            } catch (_: IOException) {
                // Stream closed.
            }
        }.apply { isDaemon = true; start() }

        try {
            if (stdin != null) {
                try {
                    process.outputStream.use { it.write(stdin) }
                } catch (_: IOException) {
                    // Process may have exited early.
                }
            } else {
                try {
                    process.outputStream.close()
                } catch (_: IOException) {
                    // Ignore.
                }
            }
            val exited = process.waitFor(timeoutMs, TimeUnit.MILLISECONDS)
            if (!exited) {
                process.destroyForcibly()
                process.waitFor(1, TimeUnit.SECONDS)
                throw YpsoException(ErrorCode.TIMEOUT)
            }
            outReader.join(1_000)
            errDrainer.join(1_000)
            val exitCode = process.exitValue()
            if (exitCode == EXIT_EACCES) {
                cachedFlavor = null
                throw YpsoException(ErrorCode.ROOT_REQUIRED)
            }
            if (exitCode != 0) {
                throw YpsoException(ErrorCode.COMMAND_FAILED)
            }
            return stdout.toByteArray()
        } catch (_: InterruptedException) {
            process.destroyForcibly()
            Thread.currentThread().interrupt()
            throw YpsoException(ErrorCode.INTERRUPTED)
        } finally {
            if (process.isAlive) {
                process.destroyForcibly()
            }
        }
    }

    companion object {
        private const val PROBE_TIMEOUT_MS = 30_000L
        private const val MAX_OUTPUT_BYTES = 4 * 1024 * 1024
        private const val EXIT_EACCES = 13

        val FALLBACK_BINARIES = listOf(
            "/product/bin/su",
            "/system/bin/su",
            "/system/xbin/su",
            "/sbin/su",
            "/su/bin/su",
        )
    }
}
