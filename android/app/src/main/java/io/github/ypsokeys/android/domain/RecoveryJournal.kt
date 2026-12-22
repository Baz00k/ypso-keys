package io.github.ypsokeys.android.domain

import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.nio.channels.FileChannel
import java.nio.file.AtomicMoveNotSupportedException
import java.nio.file.Files
import java.nio.file.StandardCopyOption.ATOMIC_MOVE
import java.nio.file.StandardCopyOption.REPLACE_EXISTING
import java.nio.file.StandardOpenOption
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** What cleanup needs after an extraction is interrupted. Holds no pump data. */
data class RecoveryRecord(
    val packageName: String,
    val helperPath: String,
    val bluetoothWasOn: Boolean,
    val helperPid: Int? = null,
)

interface RecoveryJournalStore {
    fun exists(): Boolean

    fun read(): RecoveryRecord?

    fun write(record: RecoveryRecord)

    fun clear()
}

class FileRecoveryJournalStore(private val file: File) : RecoveryJournalStore {
    private val directory: File? = file.absoluteFile.parentFile
    private val temporary = File(directory, file.name + ".next")

    override fun exists(): Boolean = file.exists()

    /**
     * Returns null when there is no journal. A malformed journal stays in place for inspection and
     * throws [ErrorCode.INVALID_RECOVERY].
     */
    override fun read(): RecoveryRecord? {
        if (!file.exists()) return null
        val text = try {
            file.readText()
        } catch (_: IOException) {
            throw YpsoException(ErrorCode.FILE_READ)
        }
        return parseJsonObject(text)?.let(::decode)
            ?: throw YpsoException(ErrorCode.INVALID_RECOVERY)
    }

    /** Replaces the journal only once the new version is fully on disk. */
    override fun write(record: RecoveryRecord) {
        // A record that read() would refuse must never become the only trace of a run.
        if (!isValid(record)) throw YpsoException(ErrorCode.INVALID_RECOVERY)
        try {
            FileOutputStream(temporary).use { stream ->
                stream.write(encode(record).toDocumentText().toByteArray())
                stream.flush()
                stream.fd.sync()
            }
            try {
                Files.move(temporary.toPath(), file.toPath(), ATOMIC_MOVE, REPLACE_EXISTING)
            } catch (_: AtomicMoveNotSupportedException) {
                Files.move(temporary.toPath(), file.toPath(), REPLACE_EXISTING)
            }
        } catch (_: IOException) {
            temporary.delete()
            throw YpsoException(ErrorCode.FILE_WRITE)
        }
        syncDirectory()
    }

    override fun clear() {
        try {
            Files.deleteIfExists(temporary.toPath())
            Files.deleteIfExists(file.toPath())
        } catch (_: IOException) {
            throw YpsoException(ErrorCode.FILE_WRITE)
        }
        syncDirectory()
    }

    /** Best effort: makes the rename itself survive a power loss where the filesystem allows. */
    private fun syncDirectory() {
        try {
            directory?.let { FileChannel.open(it.toPath(), StandardOpenOption.READ) }
                ?.use { it.force(true) }
        } catch (_: IOException) {
            // The rename or deletion already happened; only its durability is in doubt.
        }
    }

    private companion object {
        const val PACKAGE = "package"
        const val HELPER_PATH = "helper_path"
        const val BLUETOOTH_WAS_ON = "bluetooth_was_on"
        const val HELPER_PID = "helper_pid"

        val REQUIRED_KEYS = setOf(PACKAGE, HELPER_PATH, BLUETOOTH_WAS_ON)

        // '~' and '=' occur in install paths such as /data/app/~~Zm9v==/pkg-YmFy==/lib/arm64.
        val ABSOLUTE_PATH = Regex("/[A-Za-z0-9_./~=-]+")

        fun encode(record: RecoveryRecord): JsonObject = buildJsonObject {
            put(PACKAGE, record.packageName)
            put(HELPER_PATH, record.helperPath)
            put(BLUETOOTH_WAS_ON, record.bluetoothWasOn)
            record.helperPid?.let { put(HELPER_PID, it) }
        }

        fun decode(value: JsonObject): RecoveryRecord? {
            if (value.keys - HELPER_PID != REQUIRED_KEYS) return null
            val pid = value[HELPER_PID].takeUnless { it is JsonNull }
            return RecoveryRecord(
                packageName = value[PACKAGE].stringOrNull() ?: return null,
                helperPath = value[HELPER_PATH].stringOrNull() ?: return null,
                bluetoothWasOn = value[BLUETOOTH_WAS_ON].booleanOrNull() ?: return null,
                helperPid = pid?.let { it.intOrNull() ?: return null },
            ).takeIf(::isValid)
        }

        fun isValid(record: RecoveryRecord): Boolean =
            PACKAGE_NAME.matches(record.packageName) &&
                ABSOLUTE_PATH.matches(record.helperPath) &&
                ".." !in record.helperPath.split("/") &&
                (record.helperPid == null || record.helperPid >= 2)
    }
}
