package io.github.ypsokeys.android.domain

enum class ExtractionStage {
    WAITING_FOR_ROOT,
    CHECKING_SOURCE,
    STOPPING_APP,
    BLUETOOTH_OFF,
    STARTING_HELPER,
    READING_KEY,
    CLEANING_UP,
    SAVING_SESSION,
}

data class PreflightStatus(
    val isArm64: Boolean,
    val isMainUser: Boolean,
    val hasElevatedAccess: Boolean,
    val helperReady: Boolean,
    val sourceAppInstalled: Boolean,
    val aapsInstalled: Boolean,
    val pendingRecovery: Boolean,
    val installedProfileIds: Set<String> = emptySet(),
) {
    /** AAPS is not needed to read the key, only to import it afterwards. */
    val canExtract: Boolean
        get() = isArm64 && isMainUser && hasElevatedAccess && helperReady && sourceAppInstalled &&
            !pendingRecovery
}

data class RecoveryResult(
    val recovered: Boolean,
    val sourceAppStopped: Boolean,
    val bluetoothRestored: Boolean,
)

/** Reads the key on this phone. Failures are [YpsoException]s. */
interface ExtractionRunner {
    suspend fun checkPreflight(
        profile: SourceProfile,
        availableProfiles: List<SourceProfile> = listOf(profile),
        onStage: (ExtractionStage) -> Unit = {},
    ): PreflightStatus

    /** Cleans up after an interrupted extraction recorded in the [RecoveryJournalStore]. */
    suspend fun recover(onStage: (ExtractionStage) -> Unit = {}): RecoveryResult

    suspend fun extract(
        profile: SourceProfile,
        expectedMac: String? = null,
        onStage: (ExtractionStage) -> Unit = {},
    ): Session

    /** Asks a running extraction to stop. Cleanup still runs in full. */
    fun cancel()
}
