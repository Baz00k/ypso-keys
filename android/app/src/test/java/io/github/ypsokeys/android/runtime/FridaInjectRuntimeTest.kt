package io.github.ypsokeys.android.runtime

import io.github.ypsokeys.android.domain.CamApsPstoreIdentity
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

    @Test
    fun camApsPstoreIdentityHashesAndInvertsYpsoPumpMacs() {
        val hash1 = "A7C081C9C5E6D723BEF5A6FFA2B9AAB45321D958DB9D4F5EC460B8307DFDF7C0"
        val hash2 = "596D130253657845CC1A42A980A4FA33EB018262E45B645CCBB0BCDE3A841A05"
        val nonYpsoHash = "17226B1F68AEBACDEF0746450F642874638B295707EF73FB2C6BB7F88E89929F"

        assertEquals(hash1, CamApsPstoreIdentity.hashForMac("ec:2a:f0:01:e2:40"))
        assertEquals(hash2, CamApsPstoreIdentity.hashForMac("EC:2A:F0:00:00:01"))
        assertEquals(nonYpsoHash, CamApsPstoreIdentity.hashForMac("AA:BB:CC:DD:EE:FF"))

        val batch = CamApsPstoreIdentity.resolveIdentities(listOf(hash1.lowercase(), nonYpsoHash, hash2))
        assertEquals(
            mapOf(
                hash1 to ("EC:2A:F0:01:E2:40" to "10123456"),
                hash2 to ("EC:2A:F0:00:00:01" to "10000001"),
            ),
            batch,
        )

        assertEquals(
            "AA:BB:CC:DD:EE:FF" to "99999999",
            CamApsPstoreIdentity.resolveIdentity(nonYpsoHash, "aa:bb:cc:dd:ee:ff", "99999999"),
        )
        val mismatch = assertFailsWith<YpsoException> {
            CamApsPstoreIdentity.resolveIdentity(hash1, "EC:2A:F0:00:00:01")
        }
        assertEquals(ErrorCode.PUMP_MISMATCH, mismatch.code)
        val invalid = assertFailsWith<YpsoException> {
            CamApsPstoreIdentity.resolveIdentity("not-a-hash")
        }
        assertEquals(ErrorCode.INVALID_SOURCE, invalid.code)
    }

    @Test
    fun resolveCamApsPstoreHandlesSingleMultiAndExpectedMacCases() {
        val ypso1 = "A7C081C9C5E6D723BEF5A6FFA2B9AAB45321D958DB9D4F5EC460B8307DFDF7C0"
        val ypso2 = "596D130253657845CC1A42A980A4FA33EB018262E45B645CCBB0BCDE3A841A05"
        val otherDevice = "17226B1F68AEBACDEF0746450F642874638B295707EF73FB2C6BB7F88E89929F"

        // Empty listing -> PREFERENCES_MISSING
        val missing = assertFailsWith<YpsoException> {
            FridaInjectParser.resolveCamApsPstore("other_prefs.xml\n")
        }
        assertEquals(ErrorCode.CAPTURE_FAILED, missing.code)
        assertEquals("PREFERENCES_MISSING", missing.detailCode)

        // Single store (lowercase stem preserved in preferences name, uppercase in pstoreHash)
        val single = FridaInjectParser.resolveCamApsPstore("other.xml\n${ypso1.lowercase()}.pstore.xml\n")
        assertEquals(
            ResolvedPstore(
                preferencesName = "${ypso1.lowercase()}.pstore",
                preferencesPath = "shared_prefs/${ypso1.lowercase()}.pstore.xml",
                pstoreHash = ypso1,
            ),
            single,
        )

        // Multiple stores where only one is a YpsoPump (ignores non-YpsoPump CGM store)
        val singleYpso = FridaInjectParser.resolveCamApsPstore("$otherDevice.pstore.xml\n$ypso2.pstore.xml\n")
        assertEquals(
            ResolvedPstore("$ypso2.pstore", "shared_prefs/$ypso2.pstore.xml", ypso2),
            singleYpso,
        )

        // Multiple YpsoPump stores without expectedMac -> AMBIGUOUS_KEY_RECORD
        val ambiguous = assertFailsWith<YpsoException> {
            FridaInjectParser.resolveCamApsPstore("$ypso1.pstore.xml\n$ypso2.pstore.xml\n")
        }
        assertEquals(ErrorCode.CAPTURE_FAILED, ambiguous.code)
        assertEquals("AMBIGUOUS_KEY_RECORD", ambiguous.detailCode)

        // Multiple YpsoPump stores WITH expectedMac -> selects the requested pump
        val selected = FridaInjectParser.resolveCamApsPstore(
            "$ypso1.pstore.xml\n$ypso2.pstore.xml\n",
            expectedMac = "ec:2a:f0:01:e2:40",
        )
        assertEquals(
            ResolvedPstore("$ypso1.pstore", "shared_prefs/$ypso1.pstore.xml", ypso1),
            selected,
        )

        // expectedMac not present -> PUMP_MISMATCH
        val wrongPump = assertFailsWith<YpsoException> {
            FridaInjectParser.resolveCamApsPstore(
                "$ypso2.pstore.xml\n",
                expectedMac = "EC:2A:F0:01:E2:40",
            )
        }
        assertEquals(ErrorCode.PUMP_MISMATCH, wrongPump.code)
    }

    @Test
    fun parseInjectLineDecodesCamApsBareFieldEnvelope() {
        val syntheticKey = "000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f"
        val line = """{"type":"send","payload":{"ypso_keys":1,"ok":true,"data":{"shared_key":"$syntheticKey","created_at":"1767225600000","reboot_counter":"16","app_version":"1.4(193).201"}}}"""
        val success = assertIs<InjectMessage.Success>(FridaInjectParser.parseInjectLine(line))
        assertEquals(syntheticKey, success.raw.sharedKey)
        assertNull(success.raw.pumpUuid)
        assertNull(success.raw.pumpSerial)
        assertEquals("1.4(193).201", success.raw.appVersion)
    }
}
