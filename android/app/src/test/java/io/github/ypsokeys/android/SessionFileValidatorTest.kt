package io.github.ypsokeys.android

import io.github.ypsokeys.android.domain.ErrorCode
import io.github.ypsokeys.android.storage.SessionFileValidator
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue
import org.junit.Test

class SessionFileValidatorTest {
    private val suffix = ".session.json"

    @Test
    fun acceptsSafeSessionNames() {
        for (name in listOf(
            "a$suffix",
            "ypso-session-10123456-20260101-000500$suffix",
            "a".repeat(120 - suffix.length) + suffix,
        )) {
            assertTrue(SessionFileValidator.isValidDisplayName(name), name)
        }
    }

    @Test
    fun rejectsUnsafeNamesAndRefusesToDeleteThem() {
        for (name in listOf(
            "", ".", "..", "photo.jpg", "session.json", "a.session.json.bak", "a.session.JSON",
            "../a$suffix", "dir/a$suffix", "a (1)$suffix", "a.session (1).json", "é$suffix",
            "a$suffix\n", "a".repeat(121 - suffix.length) + suffix,
        )) {
            assertFalse(SessionFileValidator.isValidDisplayName(name), name)
            assertFalse(SessionFileValidator.isRemovableSessionFileName(name), name)
        }
    }

    @Test
    fun suggestedNamesAreAlwaysValid() {
        for (serial in listOf("10123456", "A".repeat(64), "A".repeat(500), "../x y", "")) {
            val name = testSession(serial = serial).suggestedFileName()
            assertTrue(SessionFileValidator.isValidDisplayName(name), name)
        }
    }

    @Test
    fun laterAttemptsGetDistinctValidNames() {
        assertEquals("a$suffix", SessionFileValidator.nameForAttempt("a$suffix", 1))
        assertEquals("a-2$suffix", SessionFileValidator.nameForAttempt("a$suffix", 2))
        val longest = "a".repeat(120 - suffix.length) + suffix
        val next = SessionFileValidator.nameForAttempt(longest, 9)
        assertTrue(next.endsWith("-9$suffix"))
        assertTrue(SessionFileValidator.isValidDisplayName(next))
    }

    @Test
    fun onlySessionsAapsAcceptsMayBeSaved() {
        SessionFileValidator.requireSavable(testSession())
        assertFailsWithCode(ErrorCode.AAPS_IDENTITY_MISMATCH) {
            SessionFileValidator.requireSavable(testSession(mac = "AA:BB:CC:DD:EE:FF"))
        }
    }

    @Test
    fun readBackMustMatch() {
        val data = testSession().toDocumentBytes()
        SessionFileValidator.requireSameContent(data, data.copyOf())
        val changed = data.copyOf().also { it[10] = (it[10] + 1).toByte() }
        for (readBack in listOf(changed, data.copyOf(data.size - 1), data + 0, ByteArray(0))) {
            assertFailsWithCode(ErrorCode.TRANSFER_VERIFICATION) {
                SessionFileValidator.requireSameContent(data, readBack)
            }
        }
    }
}
