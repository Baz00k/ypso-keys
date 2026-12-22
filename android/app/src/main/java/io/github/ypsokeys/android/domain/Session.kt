package io.github.ypsokeys.android.domain

import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.security.MessageDigest
import java.time.DateTimeException
import java.time.Instant
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import java.util.Base64
import java.util.Locale
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject

private const val SCHEMA_VERSION = 1
private const val KEY_SIZE = 32
private const val KEY_LIFETIME_DAYS = 28L

object AapsIdentity {
    private val AAPS_SERIAL = Regex("10[0-9]{6}")
    internal const val SERIAL_BASE = 10_000_000
    internal const val SERIAL_RANGE = 1_000_000

    /**
     * Whether the AAPS YpsoPump driver accepts this pair: a serial `10xxxxxx` whose Bluetooth
     * address is `EC:2A:F0` followed by the serial minus 10,000,000 in hex.
     */
    fun isValid(serial: String, mac: String): Boolean {
        if (!AAPS_SERIAL.matches(serial)) return false
        val offset = serial.toInt() - SERIAL_BASE
        val expected = "EC:2A:F0:%02X:%02X:%02X"
            .format(Locale.ROOT, offset shr 16, (offset shr 8) and 0xFF, offset and 0xFF)
        return mac.uppercase() == expected
    }
}

/** CamAPS FX / HX `.pstore` filename hash helpers; matches `model.py`. */
object CamApsPstoreIdentity {
    internal val PSTORE_HASH = Regex("[0-9A-Fa-f]{64}")

    /** Uppercase SHA-256 of the 6-byte pump Bluetooth address. */
    fun hashForMac(mac: String): String {
        val normalized = SessionCodec.parseMacAddress(mac)
        val raw = hexToBytes(normalized.replace(":", ""))
        return MessageDigest.getInstance("SHA-256").digest(raw).toHex().uppercase(Locale.ROOT)
    }

    /** Recovers `{UPPER_HASH: (mac, serial)}` for YpsoPump `.pstore` hashes in a single pass. */
    fun resolveIdentities(pstoreHashes: Iterable<String>): Map<String, Pair<String, String>> {
        val targets = LinkedHashMap<String, ByteArray>()
        for (value in pstoreHashes) {
            if (PSTORE_HASH.matches(value)) {
                val upper = value.uppercase(Locale.ROOT)
                targets.putIfAbsent(upper, hexToBytes(upper))
            }
        }
        if (targets.isEmpty()) return emptyMap()

        val count = targets.size
        val targetStems = arrayOfNulls<String>(count)
        val targetDigests = arrayOfNulls<ByteArray>(count)
        val targetPrefixes = LongArray(count)
        val matched = BooleanArray(count)
        var idx = 0
        for ((stem, digest) in targets) {
            targetStems[idx] = stem
            targetDigests[idx] = digest
            targetPrefixes[idx] = firstEightBytes(digest)
            idx++
        }

        val found = LinkedHashMap<String, Pair<String, String>>(count)
        var remaining = count
        val sha = MessageDigest.getInstance("SHA-256")
        val macBuf = byteArrayOf(0xEC.toByte(), 0x2A, 0xF0.toByte(), 0, 0, 0)
        val outBuf = ByteArray(32)

        outer@ for (hi in 0 until 16) {
            macBuf[3] = hi.toByte()
            for (mid in 0 until 256) {
                val base = (hi shl 16) or (mid shl 8)
                if (base >= AapsIdentity.SERIAL_RANGE) break
                macBuf[4] = mid.toByte()
                val limit = minOf(256, AapsIdentity.SERIAL_RANGE - base)
                for (lo in 0 until limit) {
                    macBuf[5] = lo.toByte()
                    sha.update(macBuf)
                    sha.digest(outBuf, 0, 32)
                    val prefix = firstEightBytes(outBuf)
                    for (t in 0 until count) {
                        if (!matched[t] && targetPrefixes[t] == prefix &&
                            targetDigests[t]!!.contentEquals(outBuf)
                        ) {
                            matched[t] = true
                            val mac = "EC:2A:F0:%02X:%02X:%02X".format(Locale.ROOT, hi, mid, lo)
                            val serial = (AapsIdentity.SERIAL_BASE + (base or lo)).toString()
                            found[targetStems[t]!!] = mac to serial
                            remaining--
                            if (remaining == 0) break@outer
                        }
                    }
                }
            }
        }
        return found
    }

    /** Recovers `(mac, serial)` from a CamAPS `<64-hex>.pstore` filename hash. */
    fun resolveIdentity(
        pstoreHash: String?,
        expectedMac: String? = null,
        explicitSerial: String? = null,
    ): Pair<String, String> {
        if (pstoreHash == null || !PSTORE_HASH.matches(pstoreHash)) {
            throw YpsoException(ErrorCode.INVALID_SOURCE)
        }
        val upper = pstoreHash.uppercase(Locale.ROOT)
        if (expectedMac != null) {
            val mac = SessionCodec.parseMacAddress(expectedMac)
            if (hashForMac(mac) != upper) {
                throw YpsoException(ErrorCode.PUMP_MISMATCH)
            }
            if (mac.startsWith("EC:2A:F0:")) {
                val offset = mac.substring(9).replace(":", "").toInt(16)
                if (offset in 0 until AapsIdentity.SERIAL_RANGE) {
                    return mac to (AapsIdentity.SERIAL_BASE + offset).toString()
                }
            }
            if (explicitSerial != null) {
                return mac to explicitSerial
            }
            throw YpsoException(ErrorCode.INVALID_SOURCE)
        }
        return resolveIdentities(listOf(upper))[upper]
            ?: throw YpsoException(ErrorCode.INVALID_SOURCE)
    }

    private fun hexToBytes(hex: String): ByteArray =
        ByteArray(hex.length / 2) { hex.substring(it * 2, it * 2 + 2).toInt(16).toByte() }

    private fun firstEightBytes(bytes: ByteArray): Long =
        ((bytes[0].toLong() and 0xFF) shl 56) or
            ((bytes[1].toLong() and 0xFF) shl 48) or
            ((bytes[2].toLong() and 0xFF) shl 40) or
            ((bytes[3].toLong() and 0xFF) shl 32) or
            ((bytes[4].toLong() and 0xFF) shl 24) or
            ((bytes[5].toLong() and 0xFF) shl 16) or
            ((bytes[6].toLong() and 0xFF) shl 8) or
            (bytes[7].toLong() and 0xFF)
}

data class SessionSource(
    val profile: String,
    val packageName: String,
    val appVersion: String,
    val identity: String,
)

/** Everything about a session that is safe to show. */
data class SessionSummary(
    val schemaVersion: Int,
    val pumpMac: String,
    val pumpSerial: String,
    val keyFingerprint: String,
    val createdAt: Instant,
    val expiresAt: Instant,
    val capturedAt: Instant,
    val source: SessionSource,
    val aapsIdentityOk: Boolean,
)

/** Values as read from the source app, before any validation. */
data class RawExtraction(
    val sharedKey: String?,
    val createdAt: String?,
    val rebootCounter: String?,
    val pumpUuid: String?,
    val pumpSerial: String?,
    val appVersion: String?,
    val pstoreHash: String? = null,
) {
    /** Replaces the generated version, which would print the key. */
    override fun toString(): String = "RawExtraction(<redacted>)"
}

class Session(
    sharedKey: ByteArray,
    val pumpMac: String,
    val pumpSerial: String,
    val createdAt: Instant,
    val capturedAt: Instant,
    val rebootCounter: Int?,
    val source: SessionSource,
) {
    private val sharedKey: ByteArray = sharedKey.copyOf()

    /** The first 16 hex digits of the key's SHA-256: identifies the key without revealing it. */
    val fingerprint: String =
        MessageDigest.getInstance("SHA-256").digest(this.sharedKey).toHex().take(16)

    /** Latest time the pump may still accept the key. */
    val expiresAt: Instant get() = createdAt.plus(KEY_LIFETIME_DAYS, ChronoUnit.DAYS)

    val aapsIdentityOk: Boolean get() = AapsIdentity.isValid(pumpSerial, pumpMac)

    fun copySharedKey(): ByteArray = sharedKey.copyOf()

    /** The secret key. Only for writing the session document; never log or display it. */
    internal fun sharedKeyHex(): String = sharedKey.toHex()

    fun summary(): SessionSummary = SessionSummary(
        schemaVersion = SCHEMA_VERSION,
        pumpMac = pumpMac,
        pumpSerial = pumpSerial,
        keyFingerprint = fingerprint,
        createdAt = createdAt,
        expiresAt = expiresAt,
        capturedAt = capturedAt,
        source = source,
        aapsIdentityOk = aapsIdentityOk,
    )

    /** The schema-v1 session file, byte for byte what the desktop app writes. */
    fun toDocumentBytes(): ByteArray = SessionCodec.encodeDocument(
        sharedKeyHex = sharedKeyHex(),
        pumpMac = pumpMac,
        pumpSerial = pumpSerial,
        createdAt = createdAt,
        capturedAt = capturedAt,
        rebootCounter = rebootCounter?.toLong(),
        source = source,
    )

    fun suggestedFileName(): String {
        // A loaded session always has a safe serial; one built directly might not.
        val serial = pumpSerial.replace(UNSAFE_FILE_NAME_CHARS, "_").take(MAX_SERIAL_LENGTH)
        return "ypso-session-$serial-${FILE_NAME_TIME.format(capturedAt)}.session.json"
    }

    override fun equals(other: Any?): Boolean =
        this === other || other is Session &&
            MessageDigest.isEqual(sharedKey, other.sharedKey) &&
            pumpMac == other.pumpMac &&
            pumpSerial == other.pumpSerial &&
            createdAt == other.createdAt &&
            capturedAt == other.capturedAt &&
            rebootCounter == other.rebootCounter &&
            source == other.source

    override fun hashCode(): Int =
        listOf(fingerprint, pumpMac, pumpSerial, createdAt, capturedAt, rebootCounter, source)
            .hashCode()

    override fun toString(): String =
        "Session(fingerprint=$fingerprint, pumpSerial=$pumpSerial, pumpMac=$pumpMac, " +
            "createdAt=$createdAt, expiresAt=$expiresAt, capturedAt=$capturedAt)"

    private companion object {
        const val MAX_SERIAL_LENGTH = 64
        val UNSAFE_FILE_NAME_CHARS = Regex("[^A-Za-z0-9_-]")
        val FILE_NAME_TIME: DateTimeFormatter =
            DateTimeFormatter.ofPattern("yyyyMMdd-HHmmss", Locale.ROOT).withZone(ZoneOffset.UTC)
    }
}

/** Reads and writes session documents and raw values with the same rules as `model.py`. */
object SessionCodec {
    private val DOCUMENT_KEYS = setOf(
        "schema_version",
        "pump",
        "shared_key",
        "created_at",
        "captured_at",
        "reboot_counter",
        "source",
    )
    private val PUMP_KEYS = setOf("mac", "serial")
    private val SOURCE_KEYS = setOf("profile", "package", "app_version", "identity")

    /** Written by early desktop versions; accepted but never kept, as it identifies a device. */
    private const val LEGACY_SOURCE_KEY = "donor"

    private const val CLOCK_TOLERANCE_MINUTES = 5L
    private const val SECONDS_PER_DAY = 24 * 60 * 60
    private val YEARS = 2020..2100

    private val MAC = Regex("(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}")
    private val HEX_KEY = Regex("[a-fA-F0-9]{64}")
    private val BASE64_KEY = Regex("[A-Za-z0-9+/]{43}=")
    private val SERIAL = Regex("[A-Za-z0-9_-]{1,64}")
    private val SOURCE_VALUE = Regex("[A-Za-z0-9_.:() -]{1,200}")
    private val EPOCH_MILLIS = Regex("[0-9]{13}")
    private val RAW_COUNTER = Regex("[0-9]{1,10}")
    private val PUMP_UUID = Regex("00000000-0000-0000-0000-([a-fA-F0-9]{12})")

    // The calendar forms of Python's datetime.fromisoformat, with a required UTC offset.
    private val TIMESTAMP = Regex(
        "([0-9]{4})(?:-([0-9]{2})-([0-9]{2})|([0-9]{2})([0-9]{2}))" +
            "[^Z]" +
            "([0-9]{2})(?::([0-9]{2})(?::([0-9]{2})(?:[.,]([0-9]+))?)?" +
            "|([0-9]{2})(?:([0-9]{2})(?:[.,]([0-9]+))?)?)?" +
            "(?:Z|([+-])([0-9]{2})(?::([0-9]{2})(?::([0-9]{2}))?|([0-9]{2})([0-9]{2})?)?)",
    )

    fun parseMacAddress(value: String?): String {
        if (value == null || !MAC.matches(value)) fail(ErrorCode.INVALID_IDENTITY)
        return value.uppercase()
    }

    fun parseKeyBytes(value: String?, encoding: String = "hex"): ByteArray {
        val key = when {
            value == null -> null
            encoding == "hex" && HEX_KEY.matches(value) ->
                ByteArray(KEY_SIZE) { value.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
            encoding == "base64" && BASE64_KEY.matches(value) -> Base64.getDecoder().decode(value)
            else -> null
        }
        if (key == null || key.size != KEY_SIZE || key.all { it == 0.toByte() }) {
            fail(ErrorCode.INVALID_KEY)
        }
        return key
    }

    fun parseTimestamp(value: String?): Instant {
        val match = value?.let(TIMESTAMP::matchEntire) ?: fail(ErrorCode.INVALID_DATE)
        val groups = match.groupValues

        // Each part has one group per notation, of which at most one matched.
        fun number(vararg indexes: Int): Int =
            indexes.joinToString("") { groups[it] }.ifEmpty { "0" }.toInt()

        // Python keeps microseconds and drops anything finer.
        val fraction = (groups[9] + groups[12]).take(6).padEnd(6, '0').toInt()
        val offsetHours = number(14)
        val offsetMinutes = number(15, 17)
        val offsetSeconds = number(16, 18)
        val offset = (offsetHours * 60 + offsetMinutes) * 60 + offsetSeconds
        val year = number(1)
        // As in Python, the year is checked as written, before converting to UTC.
        if (year !in YEARS || offsetMinutes > 59 || offsetSeconds > 59 || offset >= SECONDS_PER_DAY) {
            fail(ErrorCode.INVALID_DATE)
        }
        return try {
            LocalDate.of(year, number(2, 4), number(3, 5))
                .atTime(LocalTime.of(number(6), number(7, 10), number(8, 11), fraction * 1_000))
                .toInstant(ZoneOffset.UTC)
                .minusSeconds(if (groups[13] == "-") -offset.toLong() else offset.toLong())
        } catch (_: DateTimeException) {
            fail(ErrorCode.INVALID_DATE)
        }
    }

    fun formatIsoUtc(instant: Instant): String = instant.truncatedTo(ChronoUnit.SECONDS).toString()

    fun load(data: ByteArray, now: Instant = Instant.now()): Session {
        val document = decodeUtf8(data)?.let(::parseJsonObject) ?: fail(ErrorCode.INVALID_SESSION)
        val pump = document["pump"]
        requireSession(document.keys == DOCUMENT_KEYS)
        requireSession(document["schema_version"].intOrNull() == SCHEMA_VERSION)
        if (pump !is JsonObject || pump.keys != PUMP_KEYS) fail(ErrorCode.INVALID_SESSION)

        val key = parseKeyBytes(document["shared_key"].stringOrNull())
        val mac = parseMacAddress(pump["mac"].stringOrNull())
        val serial = pump["serial"].stringOrNull()?.takeIf(SERIAL::matches)
            ?: fail(ErrorCode.INVALID_SESSION)
        val created = parseTimestamp(document["created_at"].stringOrNull())
        val captured = parseTimestamp(document["captured_at"].stringOrNull())
        requireSession(created <= captured.plus(CLOCK_TOLERANCE_MINUTES, ChronoUnit.MINUTES))
        requireSession(captured <= now.plus(CLOCK_TOLERANCE_MINUTES, ChronoUnit.MINUTES))

        val counter = document["reboot_counter"].takeUnless { it is JsonNull }?.let { value ->
            value.intOrNull()?.takeIf { it >= 0 } ?: fail(ErrorCode.INVALID_SESSION)
        }
        return Session(key, mac, serial, created, captured, counter, loadSource(document))
    }

    private fun loadSource(document: JsonObject): SessionSource {
        val source = document["source"] as? JsonObject ?: fail(ErrorCode.INVALID_SESSION)
        requireSession(source.keys - LEGACY_SOURCE_KEY == SOURCE_KEYS)
        val values = source.mapValues { (_, value) ->
            value.stringOrNull()?.takeIf(SOURCE_VALUE::matches) ?: fail(ErrorCode.INVALID_SESSION)
        }
        return SessionSource(
            profile = values.getValue("profile"),
            packageName = values.getValue("package"),
            appVersion = values.getValue("app_version"),
            identity = values.getValue("identity"),
        )
    }

    /**
     * Decodes the JSON object an extraction returns. Every value must be a string, null or absent;
     * unknown names are ignored.
     */
    fun parseRawExtraction(jsonText: String): RawExtraction {
        val raw = parseJsonObject(jsonText) ?: fail(ErrorCode.INVALID_SOURCE)
        fun text(name: String, error: ErrorCode = ErrorCode.INVALID_SOURCE): String? =
            raw[name]?.takeUnless { it is JsonNull }?.let { it.stringOrNull() ?: fail(error) }
        return RawExtraction(
            sharedKey = text("shared_key", ErrorCode.INVALID_KEY),
            createdAt = text("created_at"),
            rebootCounter = text("reboot_counter"),
            pumpUuid = text("pump_uuid"),
            pumpSerial = text("pump_serial"),
            appVersion = text("app_version"),
            pstoreHash = text("pstore_hash"),
        )
    }

    fun normalize(
        raw: RawExtraction,
        profile: SourceProfile,
        expectedMac: String? = null,
        explicitSerial: String? = null,
        now: Instant = Instant.now(),
    ): Session {
        val key = parseKeyBytes(raw.sharedKey, profile.encoding)
        val created = raw.createdAt?.takeIf(EPOCH_MILLIS::matches)?.toLong()
            ?: fail(ErrorCode.INVALID_SOURCE)
        val counter = raw.rebootCounter?.let {
            if (RAW_COUNTER.matches(it)) it.toLong() else fail(ErrorCode.INVALID_SOURCE)
        }
        val mac: String
        val serial: String
        when (profile.identity) {
            IDENTITY_MYLIFE_DB -> {
                val uuid = raw.pumpUuid?.let(PUMP_UUID::matchEntire) ?: fail(ErrorCode.INVALID_SOURCE)
                mac = parseMacAddress(uuid.groupValues[1].chunked(2).joinToString(":"))
                serial = raw.pumpSerial ?: fail(ErrorCode.INVALID_SOURCE)
                if (expectedMac != null && mac != parseMacAddress(expectedMac)) {
                    fail(ErrorCode.PUMP_MISMATCH)
                }
            }
            IDENTITY_CAMAPS_PSTORE -> {
                val resolved = CamApsPstoreIdentity.resolveIdentity(
                    pstoreHash = raw.pstoreHash,
                    expectedMac = expectedMac,
                    explicitSerial = explicitSerial,
                )
                mac = resolved.first
                serial = resolved.second
            }
            else -> {
                if (expectedMac == null || explicitSerial == null) fail(ErrorCode.IDENTITY_REQUIRED)
                mac = parseMacAddress(expectedMac)
                serial = explicitSerial
            }
        }
        // Loading the encoded document applies every remaining rule, including the counter range.
        val document = encodeDocument(
            sharedKeyHex = key.toHex(),
            pumpMac = mac,
            pumpSerial = serial,
            createdAt = Instant.ofEpochMilli(created),
            capturedAt = now,
            rebootCounter = counter,
            source = SessionSource(
                profile = profile.id,
                packageName = profile.packageName,
                appVersion = raw.appVersion ?: fail(ErrorCode.INVALID_SOURCE),
                identity = profile.identity,
            ),
        )
        return load(document, now)
    }

    internal fun encodeDocument(
        sharedKeyHex: String,
        pumpMac: String,
        pumpSerial: String,
        createdAt: Instant,
        capturedAt: Instant,
        rebootCounter: Long?,
        source: SessionSource,
    ): ByteArray = buildJsonObject {
        put("schema_version", SCHEMA_VERSION)
        putJsonObject("pump") {
            put("mac", pumpMac)
            put("serial", pumpSerial)
        }
        put("shared_key", sharedKeyHex)
        put("created_at", formatIsoUtc(createdAt))
        put("captured_at", formatIsoUtc(capturedAt))
        put("reboot_counter", rebootCounter)
        putJsonObject("source") {
            put("profile", source.profile)
            put("package", source.packageName)
            put("app_version", source.appVersion)
            put("identity", source.identity)
        }
    }.toDocumentText().toByteArray()

    private fun decodeUtf8(data: ByteArray): String? =
        try {
            // Unlike String(data), a new decoder rejects malformed input instead of replacing it.
            Charsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(data)).toString()
        } catch (_: CharacterCodingException) {
            null
        }

    private fun requireSession(condition: Boolean) {
        if (!condition) fail(ErrorCode.INVALID_SESSION)
    }

    private fun fail(code: ErrorCode): Nothing = throw YpsoException(code)
}

internal fun ByteArray.toHex(): String =
    joinToString("") { (it.toInt() and 0xFF).toString(16).padStart(2, '0') }
