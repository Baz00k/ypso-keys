package io.github.ypsokeys.android

import io.github.ypsokeys.android.domain.ErrorCode
import io.github.ypsokeys.android.domain.Session
import io.github.ypsokeys.android.domain.SessionSource
import io.github.ypsokeys.android.domain.YpsoException
import java.io.File
import java.time.Instant
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject

/** Contract files at their real location in the repository; see app/build.gradle.kts. */
fun dataFile(name: String) = File(System.getProperty("ypso.dataDir")!!, name)

fun fixtureFile(name: String) = File(System.getProperty("ypso.fixturesDir")!!, name)

fun readJson(file: File): JsonObject = Json.parseToJsonElement(file.readText()).jsonObject

fun assertFailsWithCode(expected: ErrorCode, message: String? = null, block: () -> Unit) {
    assertEquals(expected, assertFailsWith<YpsoException>(message) { block() }.code, message)
}

fun testSession(
    key: ByteArray = ByteArray(32) { it.toByte() },
    mac: String = "EC:2A:F0:01:E2:40",
    serial: String = "10123456",
    capturedAt: Instant = Instant.parse("2026-01-01T00:05:00Z"),
    rebootCounter: Int? = 16,
) = Session(
    sharedKey = key,
    pumpMac = mac,
    pumpSerial = serial,
    createdAt = Instant.parse("2026-01-01T00:00:00Z"),
    capturedAt = capturedAt,
    rebootCounter = rebootCounter,
    source = SessionSource("mylife-maui-v1", "net.sinovo.mylife.app", "2.6.1.001", "mylife-db-v1"),
)
