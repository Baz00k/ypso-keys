package io.github.ypsokeys.android.runtime

import io.github.ypsokeys.android.domain.ErrorCode
import io.github.ypsokeys.android.domain.YpsoException
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertIs
import kotlin.test.assertNull
import kotlin.test.assertTrue

class FridaInjectRuntimeTest {

    @Test
    fun shellQuotingEscapesSingleQuotesSafely() {
        assertEquals("'simple'", ShellQuoting.quote("simple"))
        assertEquals("'a'\"'\"'b'", ShellQuoting.quote("a'b"))
        assertEquals("''", ShellQuoting.quote(""))
    }

    @Test
    fun shellQuotingRejectsUnsafePathsAndPackages() {
        assertEquals("net.sinovo.mylife.app", ShellQuoting.requirePackageName("net.sinovo.mylife.app"))
        assertFailsWith<YpsoException> { ShellQuoting.requirePackageName("bad;rm -rf /") }
        assertFailsWith<YpsoException> { ShellQuoting.requirePackageName("singleword") }

        assertEquals(
            "/data/local/tmp/ypso-keys/frida-inject-17.32.1",
            ShellQuoting.requireAbsolutePath("/data/local/tmp/ypso-keys/frida-inject-17.32.1"),
        )
        assertFailsWith<YpsoException> { ShellQuoting.requireAbsolutePath("relative/path") }
        assertFailsWith<YpsoException> { ShellQuoting.requireAbsolutePath("/data/../etc/passwd") }
        assertFailsWith<YpsoException> { ShellQuoting.requireAbsolutePath("/data/local/tmp/") }
    }

    @Test
    fun suFlavorBuildsExpectedArgv() {
        assertEquals(
            listOf("/product/bin/su", "--mount-master", "-c", "id -u"),
            SuFlavor("/product/bin/su", SuMode.MOUNT_MASTER_DASH_C).buildArgs("id -u"),
        )
        assertEquals(
            listOf("/product/bin/su", "-t", "0", "-c", "id -u"),
            SuFlavor("/product/bin/su", SuMode.TARGET_ZERO_DASH_C).buildArgs("id -u"),
        )
        assertEquals(
            listOf("/product/bin/su", "-c", "id -u"),
            SuFlavor("/product/bin/su", SuMode.DASH_C).buildArgs("id -u"),
        )
        assertEquals(
            listOf("su", "0", "sh", "-c", "id -u"),
            SuFlavor("su", SuMode.UID_ZERO_SH).buildArgs("id -u"),
        )
    }

    @Test
    fun parsePidLineAcceptsValidPidsOnly() {
        assertEquals(26535, FridaInjectParser.parsePidLine("PID=26535"))
        assertEquals(2, FridaInjectParser.parsePidLine("  PID=2  "))
        assertNull(FridaInjectParser.parsePidLine("PID=1"))
        assertNull(FridaInjectParser.parsePidLine("PID=0"))
        assertNull(FridaInjectParser.parsePidLine("PID=abc"))
        assertNull(FridaInjectParser.parsePidLine("YPSO_KEYS_DONE"))
    }

    @Test
    fun parseInjectLineDecodesSuccessEnvelope() {
        val syntheticKey = "000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f"
        val line = """{"type":"send","payload":{"ypso_keys":1,"ok":true,"data":{"shared_key":"$syntheticKey","created_at":"1767225600000","reboot_counter":"16","pump_uuid":"00000000-0000-0000-0000-ec2af001e240","pump_serial":"10123456","app_version":"2.6.1.001"}}}"""
        val message = FridaInjectParser.parseInjectLine(line)
        val success = assertIs<InjectMessage.Success>(message)
        assertEquals(syntheticKey, success.raw.sharedKey)
        assertEquals("10123456", success.raw.pumpSerial)
        assertEquals("16", success.raw.rebootCounter)
    }

    @Test
    fun parseInjectLineDecodesErrorEnvelope() {
        val line = """{"type":"send","payload":{"ypso_keys":1,"ok":false,"code":"PREFERENCES_MISSING"}}"""
        val message = FridaInjectParser.parseInjectLine(line)
        val failure = assertIs<InjectMessage.Failure>(message)
        assertEquals("PREFERENCES_MISSING", failure.detailCode)
    }

    @Test
    fun parseInjectLineIgnoresUnrelatedLinesAndRejectsMalformedProtocolWithoutLeakingSecrets() {
        assertNull(FridaInjectParser.parseInjectLine("YPSO_KEYS_DONE"))
        assertNull(FridaInjectParser.parseInjectLine("""{"type":"log","payload":"hello"}"""))

        val fakeSecret = "deadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeef"
        val malformed = """{"type":"send","payload":{"ypso_keys":1,"ok":true,"data":"$fakeSecret"}}"""
        val err = assertFailsWith<YpsoException> {
            FridaInjectParser.parseInjectLine(malformed)
        }
        assertEquals(ErrorCode.CAPTURE_PROTOCOL, err.code)
        assertFalse(err.message.orEmpty().contains(fakeSecret))
    }

    @Test
    fun parseCmdlineExecutableExtractsArgv0AndRejectsInvalidUtf8() {
        val cmdline = "/data/local/tmp/ypso-keys/frida-inject-17.32.1\u0000-f\u0000net.sinovo.mylife.app\u0000"
            .toByteArray()
        assertEquals(
            "/data/local/tmp/ypso-keys/frida-inject-17.32.1",
            FridaInjectParser.parseCmdlineExecutable(cmdline),
        )
        assertNull(FridaInjectParser.parseCmdlineExecutable(ByteArray(0)))

        val badUtf8 = byteArrayOf(0xFF.toByte(), 0xFE.toByte(), 0x00)
        val err = assertFailsWith<YpsoException> {
            FridaInjectParser.parseCmdlineExecutable(badUtf8)
        }
        assertEquals(ErrorCode.SERVER_IDENTITY, err.code)
    }

    @Test
    fun stoppedUntracedProcessDetectionMatchesZygoteFreezePattern() {
        val frozen = """
            Name:	main
            State:	T (stopped)
            Tgid:	1066
            TracerPid:	0
        """.trimIndent()
        assertTrue(FridaInjectParser.isStoppedUntracedProcess(frozen))

        val traced = frozen.replace("TracerPid:\t0", "TracerPid:\t27450")
        assertFalse(FridaInjectParser.isStoppedUntracedProcess(traced))

        val running = frozen.replace("T (stopped)", "S (sleeping)")
        assertFalse(FridaInjectParser.isStoppedUntracedProcess(running))
    }

    @Test
    fun bluetoothAndDumpsysParsersMatchDesktopRules() {
        assertEquals(true, FridaInjectParser.parseBluetoothState("  enabled: true\n  state: ON\n"))
        assertEquals(false, FridaInjectParser.parseBluetoothState("  state: OFF\n"))
        assertEquals(false, FridaInjectParser.parseBluetoothState("  state: BLE_ON\n"))
        assertNull(FridaInjectParser.parseBluetoothState("  state: TURNING_OFF\n"))

        val dumpsys = "  userId=10206\n  dataDir=/data/user/0/net.sinovo.mylife.app\n"
        assertEquals("/data/user/0/net.sinovo.mylife.app", FridaInjectParser.parseDataDir(dumpsys))

        val sha = "2b690478c4cd5cc6111111111111111111111111111111111111111111111111"
        assertEquals(sha, FridaInjectParser.parseSha256Sum("$sha  /data/user/0/file.xml\n"))
        val badSha = assertFailsWith<YpsoException> {
            FridaInjectParser.parseSha256Sum("not-a-hash /file")
        }
        assertEquals(ErrorCode.PREFERENCE_DIGEST, badSha.code)
    }
}
