package io.github.ypsokeys.android

import io.github.ypsokeys.android.domain.ErrorCode
import io.github.ypsokeys.android.domain.RawExtraction
import io.github.ypsokeys.android.domain.SessionCodec
import io.github.ypsokeys.android.domain.SourceProfileParser
import io.github.ypsokeys.android.domain.YpsoException
import java.time.Instant
import java.util.Base64
import java.util.Locale
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertNotEquals
import kotlin.test.assertNull
import kotlin.test.assertTrue
import org.junit.Test

/** Behaviour of `model.py` that the shared fixtures do not cover. */
class SessionTest {
    private val now = Instant.parse("2026-01-02T00:00:00Z")
    private val document = testSession().toDocumentBytes().decodeToString()
    private val profile = SourceProfileParser.parse(dataFile("mylife-maui-v1.json").readText())
    private val explicitProfile = profile.copy(identity = "explicit", identityConfig = null)
    private val raw = RawExtraction(
        sharedKey = testSession().sharedKeyHex(),
        createdAt = "1767225600000",
        rebootCounter = "16",
        pumpUuid = "00000000-0000-0000-0000-ec2af001e240",
        pumpSerial = "10123456",
        appVersion = "2.6.1.001",
    )

    private fun assertRejected(code: ErrorCode, old: String, new: String) {
        assertTrue(old in document, old)
        assertFailsWithCode(code, new) {
            SessionCodec.load(document.replace(old, new).toByteArray(), now)
        }
    }

    @Test
    fun documentMatchesPythonByteForByte() {
        val expected = """
            {
              "schema_version": 1,
              "pump": {
                "mac": "EC:2A:F0:01:E2:40",
                "serial": "10123456"
              },
              "shared_key": "000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f",
              "created_at": "2026-01-01T00:00:00Z",
              "captured_at": "2026-01-01T00:05:00Z",
              "reboot_counter": null,
              "source": {
                "profile": "mylife-maui-v1",
                "package": "net.sinovo.mylife.app",
                "app_version": "2.6.1.001",
                "identity": "mylife-db-v1"
              }
            }
        """.trimIndent() + "\n"
        val bytes = testSession(rebootCounter = null).toDocumentBytes()
        assertEquals(expected, bytes.decodeToString())
    }

    @Test
    fun keyIsCopiedInAndOut() {
        val key = ByteArray(32) { 1 }
        val session = testSession(key)
        key.fill(2)
        session.copySharedKey().fill(3)
        assertContentEquals(ByteArray(32) { 1 }, session.copySharedKey())
    }

    @Test
    fun equalityCoversKeyAndFields() {
        assertEquals(testSession(), testSession())
        assertEquals(testSession().hashCode(), testSession().hashCode())
        assertNotEquals(testSession(), testSession(key = ByteArray(32) { 9 }))
        assertNotEquals(testSession(), testSession(serial = "10123457"))
        assertNotEquals(testSession(), testSession(mac = "EC:2A:F0:01:E2:41"))
        assertNotEquals(testSession(), testSession(capturedAt = now))
        assertNotEquals(testSession(), testSession(rebootCounter = null))
    }

    @Test
    fun formattingIgnoresTheDeviceLocale() {
        val before = Locale.getDefault()
        try {
            Locale.setDefault(Locale.forLanguageTag("ar-EG-u-nu-arab"))
            assertTrue(testSession().aapsIdentityOk)
            assertEquals(
                "ypso-session-10123456-20260101-000500.session.json",
                testSession().suggestedFileName(),
            )
            assertEquals(document, testSession().toDocumentBytes().decodeToString())
        } finally {
            Locale.setDefault(before)
        }
    }

    @Test
    fun loadRejectsMalformedDocuments() {
        for (text in listOf("", "null", "[]", "{", "{}", "$document x")) {
            assertFailsWithCode(ErrorCode.INVALID_SESSION, text) {
                SessionCodec.load(text.toByteArray(), now)
            }
        }
        assertFailsWithCode(ErrorCode.INVALID_SESSION, "malformed UTF-8") {
            SessionCodec.load(document.toByteArray() + 0xFF.toByte(), now)
        }
    }

    @Test
    fun loadIsStrictAboutTypes() {
        for (version in listOf("\"1\"", "1.0", "1e0", "01", "null")) {
            assertRejected(
                ErrorCode.INVALID_SESSION,
                "\"schema_version\": 1",
                "\"schema_version\": $version",
            )
        }
        for (counter in listOf("\"16\"", "16.0", "2147483648", "-1", "false", "[]")) {
            assertRejected(
                ErrorCode.INVALID_SESSION,
                "\"reboot_counter\": 16",
                "\"reboot_counter\": $counter",
            )
        }
        assertRejected(ErrorCode.INVALID_IDENTITY, "\"EC:2A:F0:01:E2:40\"", "1")
        assertRejected(ErrorCode.INVALID_SESSION, "\"10123456\"", "10123456")
        assertRejected(ErrorCode.INVALID_KEY, "\"${testSession().sharedKeyHex()}\"", "null")
        assertRejected(ErrorCode.INVALID_DATE, "\"2026-01-01T00:00:00Z\"", "1767225600")
        assertRejected(ErrorCode.INVALID_SESSION, "2.6.1.001", "2.6/1")
        assertRejected(ErrorCode.INVALID_SESSION, "\"app_version\"", "\"version\"")
        assertRejected(ErrorCode.INVALID_SESSION, "\"serial\"", "\"number\"")
    }

    @Test
    fun loadChecksCaptureTimeAgainstNow() {
        val captured = testSession().capturedAt
        SessionCodec.load(document.toByteArray(), captured.minusSeconds(300))
        assertFailsWithCode(ErrorCode.INVALID_SESSION) {
            SessionCodec.load(document.toByteArray(), captured.minusSeconds(301))
        }
    }

    @Test
    fun loadAllowsCreationUpToFiveMinutesAfterCapture() {
        val created = "\"created_at\": \"2026-01-01T00:00:00Z\""
        assertTrue(created in document)
        val atLimit = document.replace(created, "\"created_at\": \"2026-01-01T00:10:00Z\"")
        SessionCodec.load(atLimit.toByteArray(), now)
        assertRejected(ErrorCode.INVALID_SESSION, created, "\"created_at\": \"2026-01-01T00:10:00.1Z\"")
    }

    @Test
    fun timestampsAcceptOffsetsAndFractions() {
        val expected = Instant.parse("2026-01-01T00:00:00Z")
        for (value in listOf(
            "2026-01-01T00:00:00Z",
            "2026-01-01 00:00:00+00:00",
            "2026-01-01T02:00:00+02:00",
            "2025-12-31T18:30-0530",
            "20260101T000000Z",
            "2026-01-01T00Z",
        )) {
            assertEquals(expected, SessionCodec.parseTimestamp(value), value)
        }
        assertEquals(
            Instant.parse("2026-01-01T00:00:00.123456Z"),
            SessionCodec.parseTimestamp("2026-01-01T00:00:00.123456789Z"),
        )
    }

    @Test
    fun timestampsRejectEverythingElse() {
        for (value in listOf(
            null, "", "2026-01-01", "2026-01-01T00:00:00", "2026-01-01T00:00:00z",
            "2026-02-30T00:00:00Z", "2026-01-01T25:00:00Z", "2026-01-01T00:00:60Z",
            "2026-01-01T00:00:00+24:00", "2019-12-31T23:59:59Z", "2101-01-01T00:00:00Z",
            " 2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z\n", "٢٠٢٦-01-01T00:00:00Z",
        )) {
            assertFailsWithCode(ErrorCode.INVALID_DATE, value) { SessionCodec.parseTimestamp(value) }
        }
        SessionCodec.parseTimestamp("2020-01-01T00:00:00Z")
        SessionCodec.parseTimestamp("2100-12-31T23:59:59Z")
    }

    @Test
    fun keysNeedTheConfiguredEncoding() {
        val key = testSession().copySharedKey()
        val base64 = Base64.getEncoder().encodeToString(key)
        assertContentEquals(key, SessionCodec.parseKeyBytes(base64, "base64"))
        assertContentEquals(key, SessionCodec.parseKeyBytes(raw.sharedKey!!.uppercase()))
        val zero = Base64.getEncoder().encodeToString(ByteArray(32))
        for ((value, encoding) in listOf(
            base64 to "hex",
            base64.trimEnd('=') to "base64",
            "$base64=" to "base64",
            zero to "base64",
            raw.sharedKey to "base64",
            raw.sharedKey to "raw",
            null to "hex",
        )) {
            assertFailsWithCode(ErrorCode.INVALID_KEY, "$encoding ${value?.length}") {
                SessionCodec.parseKeyBytes(value, encoding)
            }
        }
    }

    @Test
    fun normalizeRejectsMissingValues() {
        for (broken in listOf(
            raw.copy(createdAt = "176722560000"),
            raw.copy(rebootCounter = "12345678901"),
            raw.copy(rebootCounter = ""),
            raw.copy(pumpSerial = null),
            raw.copy(appVersion = null),
        )) {
            assertFailsWithCode(ErrorCode.INVALID_SOURCE) {
                SessionCodec.normalize(broken, profile, now = now)
            }
        }
    }

    @Test
    fun normalizeAppliesSessionRules() {
        fun assertCode(code: ErrorCode, broken: RawExtraction, mac: String? = null) =
            assertFailsWithCode(code) { SessionCodec.normalize(broken, profile, mac, now = now) }

        assertCode(ErrorCode.INVALID_SESSION, raw.copy(rebootCounter = "2147483648"))
        assertCode(ErrorCode.INVALID_SESSION, raw.copy(pumpSerial = "<xml>"))
        assertCode(ErrorCode.INVALID_SESSION, raw.copy(createdAt = "1798761600000"))
        assertCode(ErrorCode.INVALID_DATE, raw.copy(createdAt = "0000000000000"))
        assertCode(ErrorCode.INVALID_IDENTITY, raw, "nonsense")
        assertEquals(
            Int.MAX_VALUE,
            SessionCodec.normalize(raw.copy(rebootCounter = "2147483647"), profile, now = now)
                .rebootCounter,
        )
    }

    @Test
    fun explicitIdentityNeedsBothArguments() {
        val noIdentity = raw.copy(pumpUuid = null, pumpSerial = null)
        for ((mac, serial) in listOf(null to null, "ec:2a:f0:01:e2:40" to null, null to "10123456")) {
            assertFailsWithCode(ErrorCode.IDENTITY_REQUIRED) {
                SessionCodec.normalize(noIdentity, explicitProfile, mac, serial, now)
            }
        }
        val session =
            SessionCodec.normalize(noIdentity, explicitProfile, "ec:2a:f0:01:e2:40", "10123456", now)
        assertEquals("EC:2A:F0:01:E2:40", session.pumpMac)
        assertEquals("explicit", session.source.identity)
        assertEquals(now, session.capturedAt)
    }

    @Test
    fun rawExtractionMustBeAnObjectOfStrings() {
        assertFailsWithCode(ErrorCode.INVALID_SOURCE) { SessionCodec.parseRawExtraction("[]") }
        assertFailsWithCode(ErrorCode.INVALID_KEY) {
            SessionCodec.parseRawExtraction("""{"shared_key": 1}""")
        }
        assertFailsWithCode(ErrorCode.INVALID_SOURCE) {
            SessionCodec.parseRawExtraction("""{"pump_serial": 10123456}""")
        }
        assertNull(SessionCodec.parseRawExtraction("""{"extra": 1}""").sharedKey)
    }

    @Test
    fun exceptionsCarryOnlyKnownCodes() {
        assertEquals("capture_failed", YpsoException(ErrorCode.CAPTURE_FAILED).message)
        assertNull(YpsoException(ErrorCode.CAPTURE_FAILED).detailCode)
        assertEquals(
            "KEYSET_MISSING",
            YpsoException(ErrorCode.CAPTURE_FAILED, "KEYSET_MISSING").detailCode,
        )
        assertEquals(
            "unknown",
            YpsoException(ErrorCode.CAPTURE_FAILED, raw.sharedKey).detailCode,
        )
    }
}
