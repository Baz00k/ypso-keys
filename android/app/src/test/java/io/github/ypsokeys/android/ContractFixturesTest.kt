package io.github.ypsokeys.android

import io.github.ypsokeys.android.domain.AapsIdentity
import io.github.ypsokeys.android.domain.BuiltInProfiles
import io.github.ypsokeys.android.domain.ErrorCode
import io.github.ypsokeys.android.domain.KNOWN_EXTRACTION_DETAIL_CODES
import io.github.ypsokeys.android.domain.Session
import io.github.ypsokeys.android.domain.SessionCodec
import io.github.ypsokeys.android.domain.SourceProfile
import io.github.ypsokeys.android.domain.SourceProfileParser
import io.github.ypsokeys.android.domain.toCanonicalJson
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Test

/** The Android counterpart of `tests/test_contract.py`: both apps must agree on these files. */
class ContractFixturesTest {
    private val fixtures = readJson(fixtureFile("sessions.json"))
    private val errorCodes = readJson(dataFile("error-codes.json"))
    private val profileText = dataFile("mylife-maui-v1.json").readText()
    private val profile = SourceProfileParser.parse(profileText)
    private val builtInProfiles: Map<String, SourceProfile> = BuiltInProfiles.ORDERED_IDS.associateWith { id ->
        SourceProfileParser.parse(dataFile("$id.json").readText())
    }

    private fun cases(group: String): List<JsonObject> =
        fixtures.getValue(group).jsonArray.map { it.jsonObject }.also { assertTrue(it.isNotEmpty()) }

    private fun JsonObject.text(name: String): String? = this[name]?.jsonPrimitive?.contentOrNull

    private fun JsonObject.expectedError(): ErrorCode =
        assertNotNull(ErrorCode.fromWireCode(text("expected_error")!!))

    private fun JsonElement.bytes() = toString().toByteArray()

    private fun checkSession(name: String?, session: Session, expected: JsonObject) {
        for ((field, value) in expected) {
            val actual: Any? = when (field) {
                "pump_mac" -> session.pumpMac
                "pump_serial" -> session.pumpSerial
                "key_fingerprint" -> session.fingerprint
                "created_at" -> SessionCodec.formatIsoUtc(session.createdAt)
                "expires_at" -> SessionCodec.formatIsoUtc(session.expiresAt)
                "captured_at" -> SessionCodec.formatIsoUtc(session.capturedAt)
                "reboot_counter" -> session.rebootCounter
                "aaps_identity_ok" -> session.aapsIdentityOk
                "canonical_source" -> readDocument(session).getValue("source")
                else -> error("Unhandled fixture field $field")
            }
            val wanted: Any? = when (field) {
                "reboot_counter" -> value.jsonPrimitive.intOrNull
                "aaps_identity_ok" -> value.jsonPrimitive.boolean
                "canonical_source" -> value
                else -> value.jsonPrimitive.content
            }
            assertEquals(wanted, actual, "$name: $field")
        }
        assertHidesKey(name, session)
    }

    private fun readDocument(session: Session): JsonObject =
        Json
            .parseToJsonElement(session.toDocumentBytes().decodeToString()).jsonObject

    private fun assertHidesKey(name: String?, session: Session) {
        val hex = session.sharedKeyHex()
        for (text in listOf(session.toString(), session.summary().toString())) {
            assertFalse(text.contains(hex, ignoreCase = true), name)
            assertFalse(text.contains(session.copySharedKey().contentToString()), name)
        }
    }

    @Test
    fun fixtureSchemaVersions() {
        assertEquals("1", fixtures.text("schema_version"))
        assertEquals("1", errorCodes.text("schema_version"))
    }

    @Test
    fun builtInProfileParsesAndRoundTrips() {
        assertEquals("mylife-maui-v1", profile.id)
        assertEquals("net.sinovo.mylife.app", profile.packageName)
        assertEquals("files/mylifeHealthData.db", profile.identityConfig?.databasePath)
        assertEquals(SourceProfileParser.IDENTITY_QUERY, profile.identityConfig?.query)
        assertEquals("sharedKeyDate", profile.fields.createdAt)
        assertEquals(profile, SourceProfileParser.parse(profile.toCanonicalJson()))
        assertEquals(profileText.trimEnd(), profile.toCanonicalJson().trimEnd())

        val dataProfileIds = dataFile("mylife-maui-v1.json").parentFile!!
            .listFiles { file -> file.name.endsWith("-v1.json") }
            ?.map { it.name.removeSuffix(".json") }
            ?.toSet()
        assertEquals(BuiltInProfiles.ORDERED_IDS.toSet(), dataProfileIds)

        for (id in BuiltInProfiles.ORDERED_IDS) {
            val raw = dataFile("$id.json").readText()
            val parsed = builtInProfiles.getValue(id)
            assertEquals(id, parsed.id)
            assertEquals(parsed, SourceProfileParser.parse(parsed.toCanonicalJson()))
            assertEquals(raw.trimEnd(), parsed.toCanonicalJson().trimEnd(), id)
        }
    }

    @Test
    fun errorCodesMatchAndroidScope() {
        val android = errorCodes.getValue("codes").jsonArray.map { it.jsonObject }
            .filter { entry ->
                entry.getValue("scopes").jsonArray.any { it.jsonPrimitive.content == "android" }
            }
            .map { it.text("code")!! }
        assertEquals(android.sorted(), ErrorCode.entries.map { it.wireCode }.sorted())
        assertEquals(46, ErrorCode.entries.size)
        for (code in ErrorCode.entries) {
            assertEquals(code.name.lowercase(), code.wireCode)
            assertEquals(code, ErrorCode.fromWireCode(code.wireCode))
        }
        assertNull(ErrorCode.fromWireCode("adb_missing"))
    }

    @Test
    fun extractionDetailCodesMatch() {
        val details = errorCodes.getValue("extraction_detail_codes").jsonArray
            .map { it.jsonPrimitive.content }
        assertEquals(details.sorted(), KNOWN_EXTRACTION_DETAIL_CODES.sorted())
    }

    @Test
    fun validSessions() {
        for (case in cases("valid_sessions")) {
            val name = case.text("name")
            val session = SessionCodec.load(case.getValue("document").bytes())
            checkSession(name, session, case.getValue("expected").jsonObject)
            val reloaded = SessionCodec.load(session.toDocumentBytes())
            assertEquals(session, reloaded, name)
            assertContentEquals(session.toDocumentBytes(), reloaded.toDocumentBytes(), name)
        }
    }

    @Test
    fun invalidSessions() {
        for (case in cases("invalid_sessions")) {
            assertFailsWithCode(case.expectedError(), case.text("name")) {
                SessionCodec.load(case.getValue("document").bytes())
            }
        }
    }

    @Test
    fun normalizeCases() {
        for (case in cases("normalize_cases")) {
            val caseProfile = builtInProfiles.getValue(case.text("profile") ?: BuiltInProfiles.MYLIFE_ID)
            val raw = SessionCodec.parseRawExtraction(case.getValue("raw").toString())
            val session = SessionCodec.normalize(raw, caseProfile, case.text("expected_mac"))
            checkSession(case.text("name"), session, case.getValue("expected").jsonObject)
            assertFalse(raw.toString().contains(session.sharedKeyHex()))
        }
    }

    @Test
    fun normalizeInvalidCases() {
        for (case in cases("normalize_invalid_cases")) {
            val caseProfile = builtInProfiles.getValue(case.text("profile") ?: BuiltInProfiles.MYLIFE_ID)
            assertFailsWithCode(case.expectedError(), case.text("name")) {
                val raw = SessionCodec.parseRawExtraction(case.getValue("raw").toString())
                SessionCodec.normalize(raw, caseProfile, case.text("expect_pump"))
            }
        }
    }

    @Test
    fun aapsIdentityCases() {
        for (case in cases("aaps_identity_cases")) {
            assertEquals(
                case.getValue("expected").jsonPrimitive.boolean,
                AapsIdentity.isValid(case.text("serial")!!, case.text("mac")!!),
                case.toString(),
            )
        }
    }
}
