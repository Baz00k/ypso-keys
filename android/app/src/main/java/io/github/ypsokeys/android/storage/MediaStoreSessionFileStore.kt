package io.github.ypsokeys.android.storage

import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Environment
import android.provider.MediaStore
import io.github.ypsokeys.android.domain.ErrorCode
import io.github.ypsokeys.android.domain.Session
import io.github.ypsokeys.android.domain.YpsoException
import java.io.FileNotFoundException
import java.io.FileOutputStream
import java.io.IOException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.withContext

/** Saves sessions to the shared Downloads folder. Needs no storage permission. */
class MediaStoreSessionFileStore(private val context: Context) : SessionFileStore {
    private val resolver get() = context.contentResolver

    override suspend fun save(session: Session): SavedSessionFile {
        var saved: SavedSessionFile? = null
        try {
            return withContext(Dispatchers.IO) { saveBlocking(session).also { saved = it } }
        } catch (cancelled: CancellationException) {
            // The caller never learns about this file, so do not leave a key in Downloads.
            saved?.let { file ->
                withContext(NonCancellable + Dispatchers.IO) { deleteQuietly(Uri.parse(file.uriString)) }
            }
            throw cancelled
        }
    }

    private fun saveBlocking(session: Session): SavedSessionFile {
        SessionFileValidator.requireSavable(session)
        val name = session.suggestedFileName()
        val data = session.toDocumentBytes()
        for (attempt in 1..MAX_NAME_ATTEMPTS) {
            publish(SessionFileValidator.nameForAttempt(name, attempt), data)?.let { return it }
        }
        throw YpsoException(ErrorCode.DOWNLOADS_WRITE_FAILED)
    }

    /**
     * Writes and verifies one file. Returns null, leaving nothing behind, if [name] is taken: the
     * provider then renames the file to something like `x.session (1).json`, which the app would
     * no longer recognise as its own.
     */
    private fun publish(name: String, data: ByteArray): SavedSessionFile? {
        var uri: Uri? = null
        var published = false
        try {
            if (!SessionFileValidator.isValidDisplayName(name)) throw IOException()
            val row = ContentValues().apply {
                put(MediaStore.MediaColumns.DISPLAY_NAME, name)
                put(MediaStore.MediaColumns.MIME_TYPE, "application/json")
                put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS)
                put(MediaStore.MediaColumns.IS_PENDING, 1)
            }
            uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, row)
                ?: throw IOException()
            write(uri, data)
            SessionFileValidator.requireSameContent(data, read(uri))
            val done = ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING, 0) }
            if (resolver.update(uri, done, null, null) != 1) throw IOException()
            val saved = describe(uri, data.size.toLong())
            published = saved.displayName == name
            return saved.takeIf { published }
        } catch (error: YpsoException) {
            throw error
        } catch (_: Exception) {
            // Providers fail with many exception types, and their messages may hold file details.
            throw YpsoException(ErrorCode.DOWNLOADS_WRITE_FAILED)
        } finally {
            if (!published) uri?.let(::deleteQuietly)
        }
    }

    private fun write(uri: Uri, data: ByteArray) {
        val descriptor = resolver.openFileDescriptor(uri, "w") ?: throw IOException()
        descriptor.use {
            FileOutputStream(it.fileDescriptor).use { stream ->
                stream.write(data)
                stream.flush()
                stream.fd.sync()
            }
        }
    }

    private fun read(uri: Uri): ByteArray =
        resolver.openInputStream(uri)?.use { it.readBytes() } ?: throw IOException()

    private fun describe(uri: Uri, size: Long): SavedSessionFile {
        val columns =
            arrayOf(MediaStore.MediaColumns.DISPLAY_NAME, MediaStore.MediaColumns.RELATIVE_PATH)
        val cursor = resolver.query(uri, columns, null, null, null) ?: throw IOException()
        return cursor.use {
            if (!it.moveToFirst()) throw IOException()
            SavedSessionFile(uri.toString(), it.getString(0), it.getString(1), size)
        }
    }

    private fun deleteQuietly(uri: Uri) {
        try {
            resolver.delete(uri, null, null)
        } catch (_: Exception) {
            // Best effort while another failure is being reported.
        }
    }

    override suspend fun delete(saved: SavedSessionFile): Boolean = withContext(Dispatchers.IO) {
        val uri = Uri.parse(saved.uriString)
        if (!SessionFileValidator.isRemovableSessionFileName(saved.displayName) ||
            uri.authority != MediaStore.AUTHORITY
        ) {
            throw YpsoException(ErrorCode.DOWNLOADS_DELETE_FAILED)
        }
        try {
            resolver.delete(uri, null, null) > 0
        } catch (_: Exception) {
            throw YpsoException(ErrorCode.DOWNLOADS_DELETE_FAILED)
        }
    }

    override suspend fun exists(saved: SavedSessionFile): Boolean = withContext(Dispatchers.IO) {
        try {
            resolver.openFileDescriptor(Uri.parse(saved.uriString), "r")?.use { true } ?: false
        } catch (_: FileNotFoundException) {
            false
        } catch (_: SecurityException) {
            true // Still there, but no longer owned by this install of the app.
        } catch (_: Exception) {
            throw YpsoException(ErrorCode.FILE_READ)
        }
    }

    private companion object {
        const val MAX_NAME_ATTEMPTS = 9
    }
}
