package io.github.ypsokeys.android.domain

import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

// Validation uses explicit [0-9] and [A-Za-z0-9_] classes: \d and \w also match non-ASCII
// characters on Android, but not on the JVM that runs the unit tests.

/** The dotted package name rule shared by profiles and the recovery journal. */
internal val PACKAGE_NAME = Regex("[A-Za-z][A-Za-z0-9_]*(?:\\.[A-Za-z][A-Za-z0-9_]*)+")

private val JSON_INTEGER = Regex("-?(?:0|[1-9][0-9]*)")

@OptIn(ExperimentalSerializationApi::class)
private val documentJson = Json {
    prettyPrint = true
    prettyPrintIndent = "  "
}

/** Parses a JSON object, or returns null if [text] is malformed or holds another type. */
internal fun parseJsonObject(text: String): JsonObject? =
    try {
        Json.parseToJsonElement(text) as? JsonObject
    } catch (_: SerializationException) {
        null
    }

/** The value of a JSON string; null for every other type. */
internal fun JsonElement?.stringOrNull(): String? =
    (this as? JsonPrimitive)?.takeIf { it.isString }?.content

/** The value of a JSON integer literal in Int range; null for `true`, `"1"`, `1.0` and `1e0`. */
internal fun JsonElement?.intOrNull(): Int? =
    (this as? JsonPrimitive)
        ?.takeIf { !it.isString && JSON_INTEGER.matches(it.content) }
        ?.content?.toIntOrNull()

/** The value of a JSON `true` or `false`; null for every other type. */
internal fun JsonElement?.booleanOrNull(): Boolean? =
    (this as? JsonPrimitive)?.takeIf { !it.isString }?.content?.toBooleanStrictOrNull()

/** Formats like Python's `json.dumps(value, indent=2)` plus a trailing newline. */
internal fun JsonObject.toDocumentText(): String =
    buildString {
        // Only strings can hold non-ASCII characters, so escaping the finished text is safe.
        for (char in documentJson.encodeToString(JsonElement.serializer(), this@toDocumentText)) {
            if (char.code < 0x7f) {
                append(char)
            } else {
                append("\\u").append(char.code.toString(16).padStart(4, '0'))
            }
        }
        append('\n')
    }
