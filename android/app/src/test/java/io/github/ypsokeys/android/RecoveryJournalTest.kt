package io.github.ypsokeys.android

import io.github.ypsokeys.android.domain.ErrorCode
import io.github.ypsokeys.android.domain.FileRecoveryJournalStore
import io.github.ypsokeys.android.domain.RecoveryRecord
import java.io.File
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class RecoveryJournalTest {
    @get:Rule
    val folder = TemporaryFolder()

    private lateinit var file: File
    private lateinit var store: FileRecoveryJournalStore
    private val record = RecoveryRecord("net.sinovo.mylife.app", "/data/local/tmp/helper", true)

    @Before
    fun setUp() {
        file = File(folder.root, "recovery.json")
        store = FileRecoveryJournalStore(file)
    }

    private fun journal(
        packageName: String = "\"net.sinovo.mylife.app\"",
        helperPath: String = "\"/data/local/tmp/helper\"",
        bluetooth: String = "true",
        extra: String = "",
    ) = "{\"package\": $packageName, \"helper_path\": $helperPath, " +
        "\"bluetooth_was_on\": $bluetooth$extra}"

    @Test
    fun writesReadsAndClears() {
        assertFalse(store.exists())
        assertNull(store.read())
        store.write(record)
        assertTrue(store.exists())
        assertEquals(record, store.read())
        assertEquals(record, FileRecoveryJournalStore(file).read())
        store.clear()
        assertFalse(store.exists())
        assertNull(store.read())
        store.clear()
        assertEquals(emptyList(), folder.root.list()!!.toList())
    }

    @Test
    fun replacesTheRecordAndLeavesNoTemporaryFile() {
        store.write(record)
        val updated = record.copy(bluetoothWasOn = false, helperPid = 1234)
        store.write(updated)
        assertEquals(updated, store.read())
        assertEquals(listOf(file.name), folder.root.list()!!.toList())
    }

    @Test
    fun unfinishedWriteDoesNotAffectTheJournal() {
        store.write(record)
        val leftover = File(folder.root, "recovery.json.next").apply { writeText("{\"pack") }
        assertEquals(record, store.read())
        store.write(record.copy(helperPid = 2))
        assertEquals(2, store.read()?.helperPid)
        assertFalse(leftover.exists())
    }

    @Test
    fun failedWriteKeepsThePreviousRecord() {
        store.write(record)
        val blocker = File(folder.root, "recovery.json.next")
        assertTrue(File(blocker, "child").mkdirs())
        assertFailsWithCode(ErrorCode.FILE_WRITE) { store.write(record.copy(helperPid = 99)) }
        assertEquals(record, store.read())
    }

    @Test
    fun acceptsInstallPathsAndNullPid() {
        val installed = record.copy(helperPath = "/data/app/~~aB-_9w==/pkg-Zm9v==/lib/arm64/libh.so")
        store.write(installed)
        assertEquals(installed, store.read())
        file.writeText(journal(extra = ", \"helper_pid\": null"))
        assertEquals(record, store.read())
    }

    @Test
    fun malformedJournalIsRejectedAndKept() {
        val malformed = listOf(
            "",
            "{",
            "[]",
            "{}",
            journal() + "x",
            journal(packageName = "\"nodots\""),
            journal(packageName = "\"a.b;reboot\""),
            journal(packageName = "1"),
            journal(helperPath = "\"relative/helper\""),
            journal(helperPath = "\"/data/../system/bin/sh\""),
            journal(helperPath = "\"/data/local/tmp/..\""),
            journal(helperPath = "\"/data/a b\""),
            journal(helperPath = "\"/data/\$(id)\""),
            journal(helperPath = "null"),
            journal(bluetooth = "1"),
            journal(bluetooth = "\"true\""),
            journal(bluetooth = "null"),
            journal(extra = ", \"helper_pid\": -5"),
            journal(extra = ", \"helper_pid\": 0"),
            journal(extra = ", \"helper_pid\": 1"),
            journal(extra = ", \"helper_pid\": \"1234\""),
            journal(extra = ", \"helper_pid\": 12.0"),
            journal(extra = ", \"helper_pid\": true"),
            journal(extra = ", \"unknown\": 1"),
            "{\"package\": \"a.b\", \"helper_path\": \"/a\"}",
        )
        for (text in malformed) {
            file.writeText(text)
            assertFailsWithCode(ErrorCode.INVALID_RECOVERY, text) { store.read() }
            assertEquals(text, file.readText())
        }
        file.writeText(journal())
        assertEquals(record, store.read())
    }

    @Test
    fun refusesToWriteWhatItCouldNotRead() {
        store.write(record)
        for (bad in listOf(
            record.copy(packageName = "nodots"),
            record.copy(helperPath = "/data/../sh"),
            record.copy(helperPath = "helper"),
            record.copy(helperPid = 1),
            record.copy(helperPid = -1),
        )) {
            assertFailsWithCode(ErrorCode.INVALID_RECOVERY, bad.toString()) { store.write(bad) }
        }
        assertEquals(record, store.read())
    }
}
