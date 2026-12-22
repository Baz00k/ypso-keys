package io.github.ypsokeys.android.storage

import io.github.ypsokeys.android.domain.ErrorCode
import io.github.ypsokeys.android.domain.Session
import io.github.ypsokeys.android.domain.YpsoException
import java.security.MessageDigest

data class SavedSessionFile(
    val uriString: String,
    val displayName: String,
    val relativePath: String,
    val sizeBytes: Long,
)

/** Keeps session files where the AAPS file picker can see them. */
interface SessionFileStore {
    suspend fun save(session: Session): SavedSessionFile

    /** Returns false if the file was already gone. */
    suspend fun delete(saved: SavedSessionFile): Boolean

    suspend fun exists(saved: SavedSessionFile): Boolean
}

/** The storage rules that need no Android APIs. */
object SessionFileValidator {
    private const val SUFFIX = ".session.json"
    private const val MAX_LENGTH = 120
    private val DISPLAY_NAME = Regex("[A-Za-z0-9_.-]{1,$MAX_LENGTH}")

    fun isValidDisplayName(name: String): Boolean =
        DISPLAY_NAME.matches(name) && name != "." && name != ".." && name.endsWith(SUFFIX)

    /** The app deletes only files it could have written itself. */
    fun isRemovableSessionFileName(name: String): Boolean = isValidDisplayName(name)

    /** [name] for the first attempt, then `x-2.session.json`, `x-3.session.json` and so on. */
    fun nameForAttempt(name: String, attempt: Int): String {
        if (attempt == 1) return name
        val ending = "-$attempt$SUFFIX"
        return name.removeSuffix(SUFFIX).take(MAX_LENGTH - ending.length) + ending
    }

    /** AAPS would reject a session whose serial and address do not belong together. */
    fun requireSavable(session: Session) {
        if (!session.aapsIdentityOk) throw YpsoException(ErrorCode.AAPS_IDENTITY_MISMATCH)
    }

    /** Fails unless [readBack] has the same SHA-256 as [written]. */
    fun requireSameContent(written: ByteArray, readBack: ByteArray) {
        if (!MessageDigest.isEqual(sha256(written), sha256(readBack))) {
            throw YpsoException(ErrorCode.TRANSFER_VERIFICATION)
        }
    }

    private fun sha256(data: ByteArray): ByteArray =
        MessageDigest.getInstance("SHA-256").digest(data)
}
