package io.github.ypsokeys.android.ui

import io.github.ypsokeys.android.R
import io.github.ypsokeys.android.dataFile
import io.github.ypsokeys.android.domain.BuiltInProfiles
import io.github.ypsokeys.android.domain.ErrorCode
import io.github.ypsokeys.android.domain.ExtractionRunner
import io.github.ypsokeys.android.domain.ExtractionStage
import io.github.ypsokeys.android.domain.PreflightStatus
import io.github.ypsokeys.android.domain.RecoveryResult
import io.github.ypsokeys.android.domain.Session
import io.github.ypsokeys.android.domain.SourceProfile
import io.github.ypsokeys.android.domain.SourceProfileParser
import io.github.ypsokeys.android.domain.YpsoException
import io.github.ypsokeys.android.domain.toHex
import io.github.ypsokeys.android.storage.SavedSessionFile
import io.github.ypsokeys.android.storage.SessionFileStore
import io.github.ypsokeys.android.testSession
import java.time.Instant
import java.util.Base64
import java.util.concurrent.CancellationException
import javax.xml.parsers.DocumentBuilderFactory
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import kotlinx.coroutines.yield
import org.junit.After
import org.junit.Before
import org.junit.Test
import org.w3c.dom.Element

private val READY = PreflightStatus(
    isArm64 = true,
    isMainUser = true,
    hasElevatedAccess = true,
    helperReady = true,
    sourceAppInstalled = true,
    aapsInstalled = true,
    pendingRecovery = false,
    installedProfileIds = setOf(BuiltInProfiles.MYLIFE_ID),
)

private class FakeExtractionRunner : ExtractionRunner {
    var preflight: () -> PreflightStatus = { READY }
    var recovery: () -> RecoveryResult = { RecoveryResult(true, true, true) }
    var stages = listOf<ExtractionStage>()
    var result: () -> Session = { testSession() }

    /** When set, an extraction waits for this after its last stage. */
    var gate: CompletableDeferred<Unit>? = null

    var preflightCalls = 0
    var recoverCalls = 0
    var cancelCalls = 0
    val expectedMacs = mutableListOf<String?>()
    val extractedProfiles = mutableListOf<SourceProfile>()

    override suspend fun checkPreflight(
        profile: SourceProfile,
        availableProfiles: List<SourceProfile>,
        onStage: (ExtractionStage) -> Unit,
    ): PreflightStatus {
        preflightCalls++
        onStage(ExtractionStage.WAITING_FOR_ROOT)
        yield()
        return preflight()
    }

    override suspend fun recover(onStage: (ExtractionStage) -> Unit): RecoveryResult {
        recoverCalls++
        onStage(ExtractionStage.CLEANING_UP)
        yield()
        return recovery()
    }

    override suspend fun extract(
        profile: SourceProfile,
        expectedMac: String?,
        onStage: (ExtractionStage) -> Unit,
    ): Session {
        extractedProfiles += profile
        expectedMacs += expectedMac
        for (stage in stages) {
            onStage(stage)
            yield()
        }
        gate?.await()
        return result()
    }

    override fun cancel() {
        cancelCalls++
    }
}

private class FakeSessionFileStore : SessionFileStore {
    val file = SavedSessionFile("content://media/1", "ypso.session.json", "Download/", 400)
    var saveFailure: Exception? = null
    var deletion: () -> Boolean = { true }
    var stillExists = false
    val saved = mutableListOf<Session>()
    val deleted = mutableListOf<SavedSessionFile>()

    override suspend fun save(session: Session): SavedSessionFile {
        yield()
        saveFailure?.let { throw it }
        saved += session
        return file
    }

    override suspend fun delete(saved: SavedSessionFile): Boolean {
        yield()
        deleted += saved
        return deletion()
    }

    override suspend fun exists(saved: SavedSessionFile): Boolean = stillExists
}

@OptIn(ExperimentalCoroutinesApi::class)
class WizardViewModelTest {
    private val dispatcher = StandardTestDispatcher()
    private val runner = FakeExtractionRunner()
    private val store = FakeSessionFileStore()
    private val profile = SourceProfileParser.parse(dataFile("mylife-maui-v1.json").readText())
    private val allProfiles = BuiltInProfiles.ORDERED_IDS.map { id ->
        SourceProfileParser.parse(dataFile("$id.json").readText())
    }

    @Before
    fun setMainDispatcher() = Dispatchers.setMain(dispatcher)

    @After
    fun resetMainDispatcher() = Dispatchers.resetMain()

    private fun createViewModel(profiles: List<SourceProfile> = listOf(profile)) =
        WizardViewModel(runner, store, profiles, dispatcher)

    private fun TestScope.preparedViewModel(): WizardViewModel = createViewModel().also {
        runCurrent()
        it.continueToPrepare()
        it.setPrepareConfirmed(true)
        assertTrue(it.state.canExtract)
    }

    private fun TestScope.finishedViewModel(): WizardViewModel = preparedViewModel().also {
        it.extract()
        runCurrent()
        assertEquals(WizardStep.RESULT, it.state.step)
    }

    private val WizardViewModel.state get() = uiState.value

    // Preflight

    @Test
    fun preflightRunsOnStartAndEnablesContinue() = runTest(dispatcher) {
        val viewModel = createViewModel()
        assertTrue(viewModel.state.isBusy)
        assertFalse(viewModel.state.canContinue)

        runCurrent()

        assertEquals(1, runner.preflightCalls)
        assertFalse(viewModel.state.isBusy)
        assertNull(viewModel.state.stage)
        assertTrue(viewModel.state.canContinue)
        viewModel.continueToPrepare()
        assertEquals(WizardStep.PREPARE, viewModel.state.step)
    }

    @Test
    fun missingAapsDoesNotBlockExtraction() = runTest(dispatcher) {
        runner.preflight = { READY.copy(aapsInstalled = false) }
        val viewModel = createViewModel()
        runCurrent()

        assertFalse(viewModel.state.aapsInstalled)
        assertTrue(viewModel.state.canContinue)
    }

    @Test
    fun failedCheckBlocksUntilCheckedAgain() = runTest(dispatcher) {
        runner.preflight = { READY.copy(hasElevatedAccess = false) }
        val viewModel = createViewModel()
        runCurrent()
        viewModel.continueToPrepare()
        assertEquals(WizardStep.PREFLIGHT, viewModel.state.step)

        runner.preflight = { throw YpsoException(ErrorCode.ROOT_REQUIRED) }
        viewModel.checkAgain()
        runCurrent()
        assertEquals(UiError(ErrorCode.ROOT_REQUIRED), viewModel.state.error)
        assertNull(viewModel.state.preflight)
        assertFalse(viewModel.state.needsRecovery)

        runner.preflight = { READY }
        viewModel.checkAgain()
        viewModel.checkAgain()
        runCurrent()
        assertEquals(3, runner.preflightCalls)
        assertNull(viewModel.state.error)
        assertTrue(viewModel.state.canContinue)
    }

    // Recovery

    @Test
    fun pendingRecoveryBlocksUntilRecovered() = runTest(dispatcher) {
        runner.preflight = { READY.copy(pendingRecovery = runner.recoverCalls == 0) }
        val viewModel = createViewModel()
        runCurrent()
        assertTrue(viewModel.state.needsRecovery)
        assertFalse(viewModel.state.canContinue)

        viewModel.recover()
        viewModel.recover()
        assertTrue(viewModel.state.isRecovering)
        runCurrent()

        assertEquals(1, runner.recoverCalls)
        assertEquals(2, runner.preflightCalls)
        assertEquals(RecoveryResult(true, true, true), viewModel.state.recoveryResult)
        assertFalse(viewModel.state.isRecovering)
        assertFalse(viewModel.state.needsRecovery)
        assertTrue(viewModel.state.canContinue)
    }

    @Test
    fun failedRecoveryStaysVisibleAndCanBeRetried() = runTest(dispatcher) {
        runner.preflight = { READY.copy(pendingRecovery = true) }
        runner.recovery = { throw YpsoException(ErrorCode.CLEANUP_FAILED) }
        val viewModel = createViewModel()
        runCurrent()
        viewModel.recover()
        runCurrent()

        assertEquals(UiError(ErrorCode.CLEANUP_FAILED), viewModel.state.error)
        assertNull(viewModel.state.recoveryResult)
        assertTrue(viewModel.state.needsRecovery)
        assertFalse(viewModel.state.isBusy)
    }

    // Prepare

    @Test
    fun extractionNeedsConfirmation() = runTest(dispatcher) {
        val viewModel = createViewModel()
        runCurrent()
        viewModel.continueToPrepare()
        assertFalse(viewModel.state.canExtract)
        viewModel.extract()
        runCurrent()
        assertEquals(WizardStep.PREPARE, viewModel.state.step)
        assertTrue(runner.expectedMacs.isEmpty())
    }

    @Test
    fun invalidExpectedMacIsRejectedBeforeExtraction() = runTest(dispatcher) {
        val viewModel = preparedViewModel()
        viewModel.setExpectedMac("EC:2A:F0")
        viewModel.extract()
        runCurrent()

        assertEquals(UiError(ErrorCode.INVALID_IDENTITY), viewModel.state.error)
        assertEquals(WizardStep.PREPARE, viewModel.state.step)
        assertTrue(runner.expectedMacs.isEmpty())

        viewModel.setExpectedMac(" ec:2a:f0:01:e2:40 ")
        assertNull(viewModel.state.error)
        viewModel.extract()
        runCurrent()
        assertEquals(listOf<String?>("EC:2A:F0:01:E2:40"), runner.expectedMacs)
    }

    @Test
    fun blankExpectedMacAcceptsAnyPump() = runTest(dispatcher) {
        val viewModel = preparedViewModel()
        viewModel.setExpectedMac("  ")
        viewModel.extract()
        runCurrent()
        assertEquals(listOf<String?>(null), runner.expectedMacs)
    }

    @Test
    fun goingBackChecksThePhoneAgain() = runTest(dispatcher) {
        val viewModel = preparedViewModel()
        viewModel.backToPreflight()
        runCurrent()
        assertEquals(WizardStep.PREFLIGHT, viewModel.state.step)
        assertEquals(2, runner.preflightCalls)
        assertTrue(viewModel.state.canContinue)
    }

    // Extraction

    @Test
    fun extractsSavesAndDeletesWithoutExposingTheKey() = runTest(dispatcher) {
        val session = testSession(key = ByteArray(32) { (it * 7 + 3).toByte() })
        runner.result = { session }
        runner.stages = ExtractionStage.entries - ExtractionStage.SAVING_SESSION
        val viewModel = preparedViewModel()
        val states = mutableListOf<WizardUiState>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) {
            viewModel.uiState.collect(states::add)
        }

        viewModel.extract()
        assertTrue(viewModel.state.keepScreenOn)
        runCurrent()

        assertEquals(
            ExtractionStage.entries.toList(),
            states.filter { it.step == WizardStep.EXTRACTING }.mapNotNull { it.stage },
        )
        assertEquals(WizardStep.RESULT, viewModel.state.step)
        assertFalse(viewModel.state.isBusy)
        assertFalse(viewModel.state.keepScreenOn)
        assertEquals(session.summary(), viewModel.state.summary)
        assertEquals(store.file, viewModel.state.savedFile)
        assertEquals(listOf(session), store.saved)
        assertFalse(viewModel.state.fileDeleted)

        viewModel.deleteFile()
        viewModel.deleteFile()
        runCurrent()
        assertEquals(listOf(store.file), store.deleted)
        assertTrue(viewModel.state.fileDeleted)
        assertNull(viewModel.state.error)

        val key = session.copySharedKey()
        for (state in states) {
            val text = state.toString()
            assertFalse(text.contains(key.toHex(), ignoreCase = true))
            assertFalse(text.contains(Base64.getEncoder().encodeToString(key)))
        }
        val stateTypes = listOf(WizardUiState::class.java, viewModel.state.summary!!.javaClass)
            .flatMap { it.declaredFields.map { field -> field.type } }
        assertFalse(Session::class.java in stateTypes)
        assertFalse(ByteArray::class.java in stateTypes)
    }

    @Test
    fun onlyOneExtractionRunsAtATime() = runTest(dispatcher) {
        runner.gate = CompletableDeferred()
        val viewModel = preparedViewModel()
        viewModel.extract()
        viewModel.extract()
        runCurrent()
        viewModel.extract()
        viewModel.checkAgain()
        runner.gate!!.complete(Unit)
        runCurrent()

        assertEquals(1, runner.expectedMacs.size)
        assertEquals(1, runner.preflightCalls)
        assertEquals(1, store.saved.size)
    }

    @Test
    fun cancellingReturnsToPrepare() = runTest(dispatcher) {
        runner.stages = listOf(ExtractionStage.READING_KEY)
        runner.gate = CompletableDeferred()
        runner.result = { throw YpsoException(ErrorCode.CANCELLED) }
        val viewModel = preparedViewModel()
        viewModel.extract()
        runCurrent()
        assertTrue(viewModel.state.canCancel)

        viewModel.cancelExtraction()
        viewModel.cancelExtraction()
        assertEquals(1, runner.cancelCalls)
        assertFalse(viewModel.state.canCancel)
        assertEquals(WizardStep.EXTRACTING, viewModel.state.step)

        runner.gate!!.complete(Unit)
        runCurrent()
        assertEquals(WizardStep.PREPARE, viewModel.state.step)
        assertEquals(UiError(ErrorCode.CANCELLED), viewModel.state.error)
        assertTrue(viewModel.state.canExtract)
        assertTrue(store.saved.isEmpty())
    }

    @Test
    fun keyReadDespiteCancelIsNotSaved() = runTest(dispatcher) {
        runner.gate = CompletableDeferred()
        val viewModel = preparedViewModel()
        viewModel.extract()
        runCurrent()
        viewModel.cancelExtraction()
        runner.gate!!.complete(Unit)
        runCurrent()

        assertEquals(UiError(ErrorCode.CANCELLED), viewModel.state.error)
        assertEquals(WizardStep.PREPARE, viewModel.state.step)
        assertTrue(store.saved.isEmpty())
    }

    @Test
    fun cleanupCannotBeCancelled() = runTest(dispatcher) {
        runner.stages = listOf(ExtractionStage.CLEANING_UP)
        runner.gate = CompletableDeferred()
        val viewModel = preparedViewModel()
        viewModel.extract()
        runCurrent()
        assertFalse(viewModel.state.canCancel)
        viewModel.cancelExtraction()
        assertEquals(0, runner.cancelCalls)
        runner.gate!!.complete(Unit)
        runCurrent()
        assertEquals(WizardStep.RESULT, viewModel.state.step)
    }

    @Test
    fun identityMismatchOnSaveDoesNotReachResult() = runTest(dispatcher) {
        store.saveFailure = YpsoException(ErrorCode.AAPS_IDENTITY_MISMATCH)
        val viewModel = preparedViewModel()
        viewModel.extract()
        runCurrent()

        assertEquals(WizardStep.PREPARE, viewModel.state.step)
        assertEquals(UiError(ErrorCode.AAPS_IDENTITY_MISMATCH), viewModel.state.error)
        assertNull(viewModel.state.summary)
        assertNull(viewModel.state.savedFile)
        assertFalse(viewModel.state.isBusy)
    }

    @Test
    fun captureFailureKeepsItsDetailCode() = runTest(dispatcher) {
        runner.result = { throw YpsoException(ErrorCode.CAPTURE_FAILED, "PREFERENCES_MISSING") }
        val viewModel = preparedViewModel()
        viewModel.extract()
        runCurrent()
        assertEquals(
            UiError(ErrorCode.CAPTURE_FAILED, "PREFERENCES_MISSING"),
            viewModel.state.error,
        )
    }

    @Test
    fun otherExceptionsBecomeUnexpected() = runTest(dispatcher) {
        for (failure in listOf(IllegalStateException("secret"), CancellationException("secret"))) {
            runner.result = { throw failure }
            val viewModel = preparedViewModel()
            viewModel.extract()
            runCurrent()
            assertEquals(WizardStep.PREPARE, viewModel.state.step)
            assertEquals(UiError(ErrorCode.UNEXPECTED), viewModel.state.error)
        }
    }

    @Test
    fun unfinishedCleanupGoesToRecovery() = runTest(dispatcher) {
        for (code in listOf(ErrorCode.RECOVERY_REQUIRED, ErrorCode.CLEANUP_FAILED)) {
            runner.preflight = { READY }
            val viewModel = preparedViewModel()
            val recoveriesBefore = runner.recoverCalls
            runner.preflight =
                { READY.copy(pendingRecovery = runner.recoverCalls == recoveriesBefore) }
            runner.result = { throw YpsoException(code) }
            viewModel.extract()
            runCurrent()

            assertEquals(WizardStep.PREFLIGHT, viewModel.state.step)
            assertEquals(UiError(code), viewModel.state.error)
            assertTrue(viewModel.state.needsRecovery)
            assertFalse(viewModel.state.isBusy)

            viewModel.recover()
            runCurrent()
            assertNull(viewModel.state.error)
            assertTrue(viewModel.state.canContinue)
        }
    }

    // Result

    @Test
    fun failedDeleteCanBeRetried() = runTest(dispatcher) {
        store.deletion = { throw YpsoException(ErrorCode.DOWNLOADS_DELETE_FAILED) }
        val viewModel = finishedViewModel()
        viewModel.deleteFile()
        runCurrent()
        assertEquals(UiError(ErrorCode.DOWNLOADS_DELETE_FAILED), viewModel.state.error)
        assertFalse(viewModel.state.fileDeleted)

        // Nothing was deleted, yet the file is still there.
        store.deletion = { false }
        store.stillExists = true
        viewModel.deleteFile()
        runCurrent()
        assertEquals(UiError(ErrorCode.DOWNLOADS_DELETE_FAILED), viewModel.state.error)
        assertFalse(viewModel.state.fileDeleted)

        // The user deleted it in another app.
        store.stillExists = false
        viewModel.deleteFile()
        runCurrent()
        assertNull(viewModel.state.error)
        assertTrue(viewModel.state.fileDeleted)
    }

    @Test
    fun startOverRemindsAboutTheKeyFile() = runTest(dispatcher) {
        val viewModel = finishedViewModel()
        viewModel.startOver()
        assertTrue(viewModel.state.showStartOverReminder)
        viewModel.dismissStartOver()
        viewModel.confirmStartOver()
        assertEquals(WizardStep.RESULT, viewModel.state.step)

        viewModel.startOver()
        viewModel.confirmStartOver()
        runCurrent()
        assertEquals(
            WizardUiState(
                preflight = READY,
                selectedProfile = profile,
                availableProfiles = listOf(profile),
            ),
            viewModel.state,
        )
    }

    @Test
    fun startOverAfterDeletingNeedsNoReminder() = runTest(dispatcher) {
        val viewModel = finishedViewModel()
        viewModel.deleteFile()
        runCurrent()
        viewModel.startOver()
        runCurrent()
        assertEquals(
            WizardUiState(
                preflight = READY,
                selectedProfile = profile,
                availableProfiles = listOf(profile),
            ),
            viewModel.state,
        )
    }

    @Test
    fun expiredKeyIsFlagged() = runTest(dispatcher) {
        assertFalse(finishedViewModel().state.keyExpired)
        runner.result = { testSession(capturedAt = Instant.parse("2026-02-01T00:00:00Z")) }
        assertTrue(finishedViewModel().state.keyExpired)
    }

    // Source selection (mylife + CamAPS FX / HX)

    @Test
    fun autoSelectsInstalledCamApsWhenMylifeIsMissing() = runTest(dispatcher) {
        runner.preflight = {
            READY.copy(
                sourceAppInstalled = false,
                installedProfileIds = setOf(BuiltInProfiles.CAMAPS_FX_MMOLL_ID),
            )
        }
        val viewModel = createViewModel(allProfiles)
        runCurrent()

        assertEquals(BuiltInProfiles.CAMAPS_FX_MMOLL_ID, viewModel.state.selectedProfile?.id)
        assertEquals("com.camdiab.fx_alert.mmoll", viewModel.sourcePackageName)
        assertTrue(viewModel.state.canContinue)
        assertEquals(
            listOf(BuiltInProfiles.MYLIFE_ID, BuiltInProfiles.CAMAPS_FX_MMOLL_ID),
            viewModel.state.sourceOptions.map { it.profile.id },
        )
        assertFalse(viewModel.state.sourceOptions[0].installed)
        assertTrue(viewModel.state.sourceOptions[1].installed)
    }

    @Test
    fun switchingSourceUpdatesCanContinueAndPassesChosenProfileToExtract() = runTest(dispatcher) {
        runner.preflight = {
            READY.copy(
                sourceAppInstalled = true,
                installedProfileIds = setOf(
                    BuiltInProfiles.MYLIFE_ID,
                    BuiltInProfiles.CAMAPS_FX_MGDL_ID,
                    BuiltInProfiles.CAMAPS_HX_MMOLL_ID,
                ),
            )
        }
        val viewModel = createViewModel(allProfiles)
        runCurrent()

        assertEquals(BuiltInProfiles.MYLIFE_ID, viewModel.state.selectedProfile?.id)
        assertEquals(
            listOf(
                BuiltInProfiles.MYLIFE_ID,
                BuiltInProfiles.CAMAPS_FX_MGDL_ID,
                BuiltInProfiles.CAMAPS_HX_MMOLL_ID,
            ),
            viewModel.state.sourceOptions.map { it.profile.id },
        )

        viewModel.selectProfile(BuiltInProfiles.CAMAPS_HX_MMOLL_ID)
        assertEquals(BuiltInProfiles.CAMAPS_HX_MMOLL_ID, viewModel.state.selectedProfile?.id)
        assertEquals("com.camdiab.fx_alert.hx.mmoll", viewModel.sourcePackageName)
        assertTrue(viewModel.state.canContinue)

        viewModel.continueToPrepare()
        viewModel.setPrepareConfirmed(true)
        viewModel.extract()
        runCurrent()
        assertEquals(listOf(BuiltInProfiles.CAMAPS_HX_MMOLL_ID), runner.extractedProfiles.map { it.id })
    }

    @Test
    fun showsGenericCamApsOptionWhenNoCamApsVariantIsInstalled() = runTest(dispatcher) {
        runner.preflight = {
            READY.copy(
                sourceAppInstalled = true,
                installedProfileIds = setOf(BuiltInProfiles.MYLIFE_ID),
            )
        }
        val viewModel = createViewModel(allProfiles)
        runCurrent()

        val options = viewModel.state.sourceOptions
        assertEquals(2, options.size)
        assertEquals(BuiltInProfiles.MYLIFE_ID, options[0].profile.id)
        assertTrue(options[0].installed)
        assertTrue(options[1].isGenericCamApsPlaceholder)
        assertFalse(options[1].installed)

        viewModel.selectProfile(options[1].profile.id)
        assertFalse(viewModel.state.canContinue)
    }
}

/** Text the app shows, read from the file translators work on. */
class ErrorStringsTest {
    private val strings: Map<String, String> = run {
        // The data directory is <repository>/src/ypso_keys/data.
        val file = dataFile("../../../android/app/src/main/res/values/strings.xml")
        val nodes = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(file)
            .getElementsByTagName("string")
        (0 until nodes.length).map { nodes.item(it) as Element }
            .associate { it.getAttribute("name") to it.textContent.trim() }
    }

    private val names: Map<Int, String> =
        R.string::class.java.fields.associate { it.getInt(null) to it.name }

    private fun checkText(expectedName: String, id: Int) {
        assertEquals(expectedName, names[id])
        val text = assertNotNull(strings[expectedName], expectedName)
        assertTrue(text.isNotEmpty(), expectedName)
        assertFalse(text.contains("please", ignoreCase = true), expectedName)
        assertFalse("!" in text, expectedName)
    }

    @Test
    fun everyErrorCodeHasCalmText() {
        for (code in ErrorCode.entries) {
            checkText("error_${code.wireCode}", ErrorMessages.messageRes(code))
        }
    }

    @Test
    fun everyStageHasCalmText() {
        for (stage in ExtractionStage.entries) {
            checkText("stage_${stage.name.lowercase()}", ErrorMessages.stageRes(stage))
        }
    }

    @Test
    fun everyBuiltInProfileHasCalmName() {
        for (id in BuiltInProfiles.ORDERED_IDS) {
            val resId = ErrorMessages.profileNameRes(id)
            val name = assertNotNull(names[resId], id)
            checkText(name, resId)
        }
    }
}
