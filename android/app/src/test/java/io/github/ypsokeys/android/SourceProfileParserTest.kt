package io.github.ypsokeys.android

import io.github.ypsokeys.android.domain.ErrorCode
import io.github.ypsokeys.android.domain.SourceProfileParser
import io.github.ypsokeys.android.domain.toCanonicalJson
import kotlin.test.assertEquals
import kotlin.test.assertNull
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import org.junit.Test

class SourceProfileParserTest {
    private val builtIn = readJson(dataFile("mylife-maui-v1.json"))
    private val explicit = JsonObject(
        builtIn + mapOf("identity" to JsonPrimitive("explicit"), "identity_config" to JsonNull),
    )

    private fun assertInvalid(value: JsonElement) =
        assertFailsWithCode(ErrorCode.INVALID_PROFILE, value.toString()) {
            SourceProfileParser.parse(value.toString())
        }

    private fun JsonObject.with(name: String, value: JsonElement) = JsonObject(this + (name to value))

    private fun JsonObject.with(name: String, value: String) = with(name, JsonPrimitive(value))

    private fun nested(parent: String, name: String, value: String) =
        builtIn.with(parent, builtIn.getValue(parent).jsonObject.with(name, value))

    @Test
    fun explicitIdentityHasNoConfig() {
        val profile = SourceProfileParser.parse(explicit.toString())
        assertNull(profile.identityConfig)
        assertEquals(profile, SourceProfileParser.parse(profile.toCanonicalJson()))
        assertInvalid(builtIn.with("identity", "explicit"))
        assertInvalid(explicit.with("identity", "mylife-db-v1"))
    }

    @Test
    fun rejectsWrongKeysAndTypes() {
        assertFailsWithCode(ErrorCode.INVALID_PROFILE) { SourceProfileParser.parse("not json") }
        assertInvalid(JsonNull)
        for (name in builtIn.keys) {
            assertInvalid(JsonObject(builtIn - name))
            assertInvalid(builtIn.with(name, JsonPrimitive(1)))
        }
        assertInvalid(builtIn.with("extra", "x"))
        assertInvalid(nested("fields", "extra", "x"))
        assertInvalid(nested("identity_config", "extra", "x"))
    }

    @Test
    fun rejectsUnsafeValues() {
        for (name in listOf("id", "package", "preferences", "alias")) {
            assertInvalid(builtIn.with(name, ""))
            assertInvalid(builtIn.with(name, "a b"))
            assertInvalid(builtIn.with(name, "a".repeat(201)))
        }
        for (name in listOf("nodots", "1a.b", "a.1b", "a..b", "a.b-c")) {
            assertInvalid(builtIn.with("package", name))
        }
        assertInvalid(builtIn.with("identity", "other"))
        assertInvalid(builtIn.with("encoding", "raw"))
        assertInvalid(nested("fields", "shared_key", "sharedKeyDate"))
        assertInvalid(nested("fields", "shared_key", "shared key"))
    }

    @Test
    fun rejectsUnsafePaths() {
        for (path in listOf("/absolute/prefs.xml", "../prefs.xml", "files/../prefs.xml", "a b", "")) {
            assertInvalid(builtIn.with("preferences_path", path))
            assertInvalid(explicit.with("preferences_path", path))
            assertInvalid(nested("identity_config", "database_path", path))
        }
        SourceProfileParser.parse(builtIn.with("preferences_path", "files/a..b.xml").toString())
    }

    @Test
    fun rejectsAnyOtherIdentityQuery() {
        assertInvalid(nested("identity_config", "query", "SELECT 1"))
    }

    @Test
    fun camApsPstoreProfileValidation() {
        val camAps = readJson(dataFile("camaps-fx-mgdl-v1.json"))
        val parsed = SourceProfileParser.parse(camAps.toString())
        assertNull(parsed.identityConfig)
        assertEquals("*.pstore", parsed.preferences)
        assertEquals("shared_prefs/*.pstore.xml", parsed.preferencesPath)
        assertEquals(parsed, SourceProfileParser.parse(parsed.toCanonicalJson()))

        assertInvalid(camAps.with("preferences", "custom.pstore"))
        assertInvalid(camAps.with("preferences_path", "shared_prefs/custom.pstore.xml"))
        assertInvalid(camAps.with("identity_config", builtIn.getValue("identity_config")))
    }
}
