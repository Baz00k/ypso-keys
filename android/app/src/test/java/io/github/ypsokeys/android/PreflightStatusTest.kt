package io.github.ypsokeys.android

import io.github.ypsokeys.android.domain.PreflightStatus
import kotlin.test.assertFalse
import kotlin.test.assertTrue
import org.junit.Test

class PreflightStatusTest {
    private val ready = PreflightStatus(
        isArm64 = true,
        isMainUser = true,
        hasElevatedAccess = true,
        helperReady = true,
        sourceAppInstalled = true,
        aapsInstalled = true,
        pendingRecovery = false,
    )

    @Test
    fun extractionNeedsEverythingExceptAaps() {
        assertTrue(ready.canExtract)
        assertTrue(ready.copy(aapsInstalled = false).canExtract)
        for (blocked in listOf(
            ready.copy(isArm64 = false),
            ready.copy(isMainUser = false),
            ready.copy(hasElevatedAccess = false),
            ready.copy(helperReady = false),
            ready.copy(sourceAppInstalled = false),
            ready.copy(pendingRecovery = true),
        )) {
            assertFalse(blocked.canExtract, blocked.toString())
        }
    }
}
