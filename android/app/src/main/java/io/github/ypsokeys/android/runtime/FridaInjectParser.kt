package io.github.ypsokeys.android.runtime

import io.github.ypsokeys.android.domain.ErrorCode
import io.github.ypsokeys.android.domain.RawExtraction
import io.github.ypsokeys.android.domain.SessionCodec
import io.github.ypsokeys.android.domain.YpsoException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.intOrNull

/** Safe shell identifier checks and POSIX single-quoting. */
object ShellQuoting {
    private val PACKAGE_NAME = Regex("[a-zA-Z]\\w*(?:\\.[a-zA-Z]\\w*)+")
    private val ABSOLUTE_PATH = Regex("/[A-Za-z0-9_./~=-]+")

    fun quote(value: String): String = "'" + value.replace("'", "'\"'\"'") + "'"

    fun requirePackageName(value: String): String {
        if (!PACKAGE_NAME.matches(value)) throw YpsoException(ErrorCode.INVALID_PROFILE)
        return value
    }

    fun requireAbsolutePath(value: String): String {
        if (!ABSOLUTE_PATH.matches(value) || value.endsWith("/") || ".." in value.split("/")) {
            throw YpsoException(ErrorCode.INVALID_PROFILE)
        }
        return value
    }
}

sealed interface InjectMessage {
    data class Success(val raw: RawExtraction) : InjectMessage
    data class Failure(val detailCode: String) : InjectMessage
}

/**
 * Pure-JVM parsers for device command output and frida-inject stdout framing.
 * Never echoes raw input in exceptions so secrets can never enter logs or UI errors.
 */
object FridaInjectParser {
    private val PID_LINE = Regex("^PID=(\\d{1,10})$")
    private val BLUETOOTH_STATE = Regex("^\\s*state:\\s+([A-Z_]+)\\s*$", setOf(RegexOption.MULTILINE, RegexOption.IGNORE_CASE))
    private val DATA_DIR_LINE = Regex("^\\s*dataDir=(/[^\\s]+)\\s*$", RegexOption.MULTILINE)
    private val SAFE_DATA_DIR = Regex("/[A-Za-z0-9_./-]+")
    private val SHA256_HEX = Regex("[a-f0-9]{64}")
    private val PROC_STATE_STOPPED = Regex("^State:\\s+T\\b", RegexOption.MULTILINE)
    private val PROC_TRACER_ZERO = Regex("^TracerPid:\\s+0\\b", RegexOption.MULTILINE)

    private val BLUETOOTH_OFF = setOf("OFF", "BLE_ON")
    private val BLUETOOTH_ON = setOf("ON")

    fun parsePidLine(line: String): Int? {
        val match = PID_LINE.matchEntire(line.trim()) ?: return null
        val pid = match.groupValues[1].toIntOrNull() ?: return null
        return pid.takeIf { it >= 2 }
    }

    /**
     * Parses a single stdout line from frida-inject. Returns null for unrelated lines
     * (such as our non-secret flush marker). Throws [YpsoException] with [ErrorCode.CAPTURE_PROTOCOL]
     * if a `ypso_keys` envelope is malformed.
     */
    fun parseInjectLine(line: String): InjectMessage? {
        val braceIndex = line.indexOf('{')
        if (braceIndex < 0) return null
        val candidate = line.substring(braceIndex).trim()
        val root = try {
            Json.parseToJsonElement(candidate) as? JsonObject
        } catch (_: Exception) {
            return null
        } ?: return null

        val envelope = if ((root["type"] as? JsonPrimitive)?.takeIf { it.isString }?.content == "send") {
            root["payload"] as? JsonObject ?: return null
        } else {
            root
        }

        val marker = (envelope["ypso_keys"] as? JsonPrimitive)?.takeUnless { it.isString }?.intOrNull
        if (marker != 1) return null

        val ok = (envelope["ok"] as? JsonPrimitive)?.takeUnless { it.isString }?.booleanOrNull
            ?: throw YpsoException(ErrorCode.CAPTURE_PROTOCOL)

        return if (ok) {
            if (envelope.keys != setOf("ypso_keys", "ok", "data")) {
                throw YpsoException(ErrorCode.CAPTURE_PROTOCOL)
            }
            val data = envelope["data"] as? JsonObject
                ?: throw YpsoException(ErrorCode.CAPTURE_PROTOCOL)
            InjectMessage.Success(SessionCodec.parseRawExtraction(data.toString()))
        } else {
            if (envelope.keys != setOf("ypso_keys", "ok", "code")) {
                throw YpsoException(ErrorCode.CAPTURE_PROTOCOL)
            }
            val code = (envelope["code"] as? JsonPrimitive)?.takeIf { it.isString }?.content
                ?: throw YpsoException(ErrorCode.CAPTURE_PROTOCOL)
            InjectMessage.Failure(code)
        }
    }

    fun parseCmdlineExecutable(cmdline: ByteArray): String? {
        if (cmdline.isEmpty()) return null
        val nul = cmdline.indexOf(0.toByte())
        val slice = if (nul >= 0) cmdline.copyOfRange(0, nul) else cmdline
        if (slice.isEmpty()) return null
        return try {
            val decoder = Charsets.UTF_8.newDecoder()
            decoder.decode(java.nio.ByteBuffer.wrap(slice)).toString()
        } catch (_: CharacterCodingException) {
            throw YpsoException(ErrorCode.SERVER_IDENTITY)
        }
    }

    /** True when /proc/<pid>/status shows a process stopped (SIGSTOP) with no attached tracer. */
    fun isStoppedUntracedProcess(procStatus: String): Boolean =
        PROC_STATE_STOPPED.containsMatchIn(procStatus) &&
            PROC_TRACER_ZERO.containsMatchIn(procStatus)

    /** Returns true for ON, false for OFF/BLE_ON, or null when transitional/unknown. */
    fun parseBluetoothState(dumpsysOutput: String): Boolean? {
        val state = BLUETOOTH_STATE.find(dumpsysOutput)?.groupValues?.get(1)?.uppercase() ?: return null
        return when (state) {
            in BLUETOOTH_ON -> true
            in BLUETOOTH_OFF -> false
            else -> null
        }
    }

    fun parseDataDir(dumpsysPackageOutput: String): String {
        val matches = DATA_DIR_LINE.findAll(dumpsysPackageOutput)
            .map { it.groupValues[1] }
            .toSet()
        if (matches.size != 1) throw YpsoException(ErrorCode.APP_DATA_DIR)
        val dir = matches.first()
        if (!SAFE_DATA_DIR.matches(dir) || ".." in dir.split("/")) {
            throw YpsoException(ErrorCode.APP_DATA_DIR)
        }
        return dir
    }

    fun parseSha256Sum(output: String, errorCode: ErrorCode = ErrorCode.PREFERENCE_DIGEST): String {
        val token = output.trim().split(Regex("\\s+")).firstOrNull()?.lowercase().orEmpty()
        if (!SHA256_HEX.matches(token)) throw YpsoException(errorCode)
        return token
    }
}
