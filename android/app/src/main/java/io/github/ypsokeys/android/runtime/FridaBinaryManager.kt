package io.github.ypsokeys.android.runtime

import android.content.Context
import io.github.ypsokeys.android.domain.ErrorCode
import io.github.ypsokeys.android.domain.YpsoException
import java.io.BufferedInputStream
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.security.DigestInputStream
import java.security.MessageDigest
import java.util.UUID
import org.tukaani.xz.XZInputStream

data class InstalledHelper(
    val binaryPath: String,
    val agentPath: String,
    val version: String,
)

/**
 * Installs and SHA-256-verifies the pinned frida-inject 17.32.1 (arm64) binary (stored as a
 * checksum-pinned `.xz` asset) and shared `agent.js` into `/data/local/tmp/ypso-keys/`.
 */
class FridaBinaryManager(private val context: Context) {
    fun hasBundledAssets(): Boolean =
        hasAsset(ASSET_FRIDA_INJECT_ARCHIVE) && hasAsset(ASSET_AGENT_JS)

    fun ensureInstalled(shell: RootShell): InstalledHelper {
        if (!hasBundledAssets()) {
            throw YpsoException(ErrorCode.HELPER_BINARY_MISSING)
        }
        val qDir = ShellQuoting.quote(REMOTE_DIR)
        shell.exec("mkdir -p $qDir && chmod 755 $qDir")

        if (!isRemoteBinaryValid(shell)) {
            installXzBinaryAsset(
                shell = shell,
                assetName = ASSET_FRIDA_INJECT_ARCHIVE,
                remoteTarget = REMOTE_BINARY_PATH,
                expectedArchiveSha256 = EXPECTED_ARCHIVE_SHA256,
                expectedBinarySha256 = EXPECTED_BINARY_SHA256,
            )
            if (!verifyRemoteDigest(shell, REMOTE_BINARY_PATH, EXPECTED_BINARY_SHA256)) {
                throw YpsoException(ErrorCode.FRIDA_INSTALL_VERIFICATION)
            }
            val version = remoteVersion(shell, REMOTE_BINARY_PATH)
            if (version != FRIDA_VERSION) {
                throw YpsoException(ErrorCode.FRIDA_VERSION)
            }
        }

        val agentSha = sha256Asset(ASSET_AGENT_JS)
        if (!verifyRemoteDigest(shell, REMOTE_AGENT_PATH, agentSha)) {
            installPlainAsset(
                shell = shell,
                assetName = ASSET_AGENT_JS,
                remoteTarget = REMOTE_AGENT_PATH,
                mode = "644",
                expectedSha256 = agentSha,
            )
            if (!verifyRemoteDigest(shell, REMOTE_AGENT_PATH, agentSha)) {
                throw YpsoException(ErrorCode.FRIDA_INSTALL_VERIFICATION)
            }
        }

        return InstalledHelper(
            binaryPath = REMOTE_BINARY_PATH,
            agentPath = REMOTE_AGENT_PATH,
            version = FRIDA_VERSION,
        )
    }

    private fun hasAsset(name: String): Boolean = try {
        context.assets.open(name).use { true }
    } catch (_: IOException) {
        false
    }

    private fun sha256Asset(name: String): String {
        val digest = MessageDigest.getInstance("SHA-256")
        try {
            context.assets.open(name).use { input ->
                val buf = ByteArray(64 * 1024)
                var read = input.read(buf)
                while (read != -1) {
                    digest.update(buf, 0, read)
                    read = input.read(buf)
                }
            }
        } catch (_: IOException) {
            throw YpsoException(ErrorCode.FILE_READ)
        }
        return digest.digest().toHex()
    }

    private fun isRemoteBinaryValid(shell: RootShell): Boolean =
        verifyRemoteDigest(shell, REMOTE_BINARY_PATH, EXPECTED_BINARY_SHA256) &&
            remoteVersion(shell, REMOTE_BINARY_PATH) == FRIDA_VERSION

    private fun verifyRemoteDigest(shell: RootShell, remotePath: String, expectedSha256: String): Boolean =
        try {
            val out = shell.exec("sha256sum ${ShellQuoting.quote(remotePath)}")
                .toString(Charsets.UTF_8)
            FridaInjectParser.parseSha256Sum(out, ErrorCode.FRIDA_INSTALL_VERIFICATION) == expectedSha256
        } catch (_: YpsoException) {
            false
        }

    private fun remoteVersion(shell: RootShell, remotePath: String): String? = try {
        shell.exec("${ShellQuoting.quote(remotePath)} --version")
            .toString(Charsets.UTF_8)
            .trim()
            .takeIf { it.isNotEmpty() }
    } catch (_: YpsoException) {
        null
    }

    private fun installXzBinaryAsset(
        shell: RootShell,
        assetName: String,
        remoteTarget: String,
        expectedArchiveSha256: String,
        expectedBinarySha256: String,
    ) {
        val token = UUID.randomUUID().toString().replace("-", "").take(12)
        val localTemp = File(context.cacheDir, ".ypso-$token.bin")
        val remoteTemp = "$REMOTE_DIR/.ypso-$token.bin"
        try {
            val archiveDigest = MessageDigest.getInstance("SHA-256")
            val binaryDigest = MessageDigest.getInstance("SHA-256")
            try {
                context.assets.open(assetName).use { rawIn ->
                    DigestInputStream(BufferedInputStream(rawIn), archiveDigest).use { digIn ->
                        XZInputStream(digIn).use { xzIn ->
                            FileOutputStream(localTemp).use { output ->
                                val buf = ByteArray(64 * 1024)
                                var total = 0L
                                var read = xzIn.read(buf)
                                while (read != -1) {
                                    total += read
                                    if (total > MAX_BINARY_BYTES) {
                                        throw YpsoException(ErrorCode.FRIDA_DOWNLOAD_CORRUPT)
                                    }
                                    binaryDigest.update(buf, 0, read)
                                    output.write(buf, 0, read)
                                    read = xzIn.read(buf)
                                }
                                // Drain any trailing stream bytes so archiveDigest covers the entire asset.
                                val tail = ByteArray(4096)
                                while (digIn.read(tail) != -1) {
                                    // Updating archiveDigest.
                                }
                                output.flush()
                                output.fd.sync()
                            }
                        }
                    }
                }
            } catch (error: YpsoException) {
                throw error
            } catch (_: IOException) {
                throw YpsoException(ErrorCode.FRIDA_DOWNLOAD_CORRUPT)
            }

            if (archiveDigest.digest().toHex() != expectedArchiveSha256 ||
                binaryDigest.digest().toHex() != expectedBinarySha256
            ) {
                throw YpsoException(ErrorCode.FRIDA_DOWNLOAD_CORRUPT)
            }

            copyToRemoteAtomically(shell, localTemp, remoteTemp, remoteTarget, mode = "755")
        } finally {
            localTemp.delete()
        }
    }

    private fun installPlainAsset(
        shell: RootShell,
        assetName: String,
        remoteTarget: String,
        mode: String,
        expectedSha256: String,
    ) {
        val token = UUID.randomUUID().toString().replace("-", "").take(12)
        val localTemp = File(context.cacheDir, ".ypso-$token.tmp")
        val remoteTemp = "$REMOTE_DIR/.ypso-$token.tmp"
        try {
            val digest = MessageDigest.getInstance("SHA-256")
            try {
                context.assets.open(assetName).use { input ->
                    FileOutputStream(localTemp).use { output ->
                        val buf = ByteArray(64 * 1024)
                        var read = input.read(buf)
                        while (read != -1) {
                            digest.update(buf, 0, read)
                            output.write(buf, 0, read)
                            read = input.read(buf)
                        }
                        output.flush()
                        output.fd.sync()
                    }
                }
            } catch (_: IOException) {
                throw YpsoException(ErrorCode.FILE_WRITE)
            }
            if (digest.digest().toHex() != expectedSha256) {
                throw YpsoException(ErrorCode.FRIDA_DOWNLOAD_CORRUPT)
            }
            copyToRemoteAtomically(shell, localTemp, remoteTemp, remoteTarget, mode = mode)
        } finally {
            localTemp.delete()
        }
    }

    private fun copyToRemoteAtomically(
        shell: RootShell,
        localTemp: File,
        remoteTemp: String,
        remoteTarget: String,
        mode: String,
    ) {
        val qLocal = ShellQuoting.quote(localTemp.absolutePath)
        val qRemoteTemp = ShellQuoting.quote(remoteTemp)
        val qTarget = ShellQuoting.quote(remoteTarget)
        try {
            shell.exec(
                "cp $qLocal $qRemoteTemp && chmod $mode $qRemoteTemp && mv -f $qRemoteTemp $qTarget",
                timeoutMs = 60_000,
            )
        } catch (error: YpsoException) {
            try {
                shell.exec("rm -f $qRemoteTemp")
            } catch (_: YpsoException) {
                // Best-effort cleanup.
            }
            throw error
        }
    }

    companion object {
        const val FRIDA_VERSION = "17.32.1"
        private const val MAX_BINARY_BYTES = 200L * 1024L * 1024L

        /** SHA-256 of official frida-inject-17.32.1-android-arm64.xz release archive. */
        const val EXPECTED_ARCHIVE_SHA256 =
            "7c0ce6493fcc3cd76558c405f86cc81e2456f251ac0be644155b023a1e4b5518"

        /** SHA-256 of decompressed frida-inject-17.32.1 (android-arm64) executable. */
        const val EXPECTED_BINARY_SHA256 =
            "76be72585ca2bea95033a6957a304a1844f054d7e60f729665a4e3c8811fe987"

        const val ASSET_FRIDA_INJECT_ARCHIVE = "frida-inject-$FRIDA_VERSION-android-arm64.xz"
        const val ASSET_AGENT_JS = "agent.js"
        const val REMOTE_DIR = "/data/local/tmp/ypso-keys"
        const val REMOTE_BINARY_PATH = "$REMOTE_DIR/frida-inject-$FRIDA_VERSION"
        const val REMOTE_AGENT_PATH = "$REMOTE_DIR/agent.js"
    }
}

private fun ByteArray.toHex(): String = buildString(size * 2) {
    for (byte in this@toHex) {
        val v = byte.toInt() and 0xFF
        append(HEX_CHARS[v ushr 4])
        append(HEX_CHARS[v and 0x0F])
    }
}

private const val HEX_CHARS = "0123456789abcdef"
