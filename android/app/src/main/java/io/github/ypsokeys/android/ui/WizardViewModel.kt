package io.github.ypsokeys.android.ui

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import io.github.ypsokeys.android.domain.ErrorCode
import io.github.ypsokeys.android.domain.ExtractionRunner
import io.github.ypsokeys.android.domain.ExtractionStage
import io.github.ypsokeys.android.domain.PreflightStatus
import io.github.ypsokeys.android.domain.RecoveryResult
import io.github.ypsokeys.android.domain.SessionCodec
import io.github.ypsokeys.android.domain.SessionSummary
import io.github.ypsokeys.android.domain.SourceProfile
import io.github.ypsokeys.android.domain.YpsoException
import io.github.ypsokeys.android.storage.SavedSessionFile
import io.github.ypsokeys.android.storage.SessionFileStore
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.getAndUpdate
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.flow.updateAndGet
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

enum class WizardStep { PREFLIGHT, PREPARE, EXTRACTING, RESULT }

data class UiError(val code: ErrorCode, val detailCode: String? = null)

/** Everything the screen shows. Holds only redacted session details, never the key. */
data class WizardUiState(
    val step: WizardStep = WizardStep.PREFLIGHT,
    val isBusy: Boolean = false,
    val stage: ExtractionStage? = null,
    val error: UiError? = null,
    val preflight: PreflightStatus? = null,
    val isRecovering: Boolean = false,
    val recoveryResult: RecoveryResult? = null,
    val prepareConfirmed: Boolean = false,
    val expectedMac: String = "",
    val cancelRequested: Boolean = false,
    val summary: SessionSummary? = null,
    val savedFile: SavedSessionFile? = null,
    val fileDeleted: Boolean = false,
    val showStartOverReminder: Boolean = false,
) {
    val canContinue: Boolean
        get() = step == WizardStep.PREFLIGHT && preflight?.canExtract == true && !isBusy

    /** If the check itself failed, the error is the only sign that recovery is needed. */
    val needsRecovery: Boolean
        get() = preflight?.pendingRecovery ?: (error?.code in RECOVERY_CODES)

    val canExtract: Boolean
        get() = step == WizardStep.PREPARE && preflight?.canExtract == true && prepareConfirmed &&
            !isBusy

    val canCancel: Boolean
        get() = step == WizardStep.EXTRACTING && !cancelRequested &&
            stage != ExtractionStage.CLEANING_UP && stage != ExtractionStage.SAVING_SESSION

    val canDeleteFile: Boolean
        get() = step == WizardStep.RESULT && savedFile != null && !fileDeleted && !isBusy

    val aapsInstalled: Boolean get() = preflight?.aapsInstalled == true

    /** Whether the key was already past its 28 days when it was read. */
    val keyExpired: Boolean get() = summary?.let { it.expiresAt <= it.capturedAt } == true

    val keepScreenOn: Boolean get() = step == WizardStep.EXTRACTING
}

private val RECOVERY_CODES = setOf(ErrorCode.RECOVERY_REQUIRED, ErrorCode.CLEANUP_FAILED)

/** Drives the wizard. Call it from the main thread; one operation runs at a time. */
class WizardViewModel(
    private val runner: ExtractionRunner,
    private val fileStore: SessionFileStore,
    private val profile: SourceProfile,
    private val ioDispatcher: CoroutineDispatcher = Dispatchers.IO,
) : ViewModel() {
    private val _uiState = MutableStateFlow(WizardUiState())
    val uiState: StateFlow<WizardUiState> = _uiState.asStateFlow()

    val sourcePackageName: String get() = profile.packageName

    init {
        checkAgain()
    }

    fun checkAgain() {
        val state = _uiState.value
        if (state.step != WizardStep.PREFLIGHT || state.isBusy) return
        launchBusy({ it.copy(recoveryResult = null) }) { refreshPreflight() }
    }

    fun recover() {
        val state = _uiState.value
        if (state.step != WizardStep.PREFLIGHT || state.isBusy || !state.needsRecovery) return
        launchBusy({ it.copy(isRecovering = true, recoveryResult = null) }) {
            try {
                val result = guarded { runner.recover(::reportStage) }
                _uiState.update { it.copy(recoveryResult = result) }
            } catch (failure: YpsoException) {
                _uiState.update { it.copy(error = failure.toUiError()) }
            }
            refreshPreflight()
        }
    }

    fun continueToPrepare() {
        _uiState.update {
            if (!it.canContinue) return@update it
            it.copy(step = WizardStep.PREPARE, error = null, recoveryResult = null)
        }
    }

    /** Checks the phone again, as a failed extraction may have left something to restore. */
    fun backToPreflight() {
        val state = _uiState.value
        if (state.step != WizardStep.PREPARE || state.isBusy) return
        launchBusy({ it.copy(step = WizardStep.PREFLIGHT) }) { refreshPreflight() }
    }

    fun setPrepareConfirmed(confirmed: Boolean) {
        _uiState.update {
            if (it.step == WizardStep.PREPARE) it.copy(prepareConfirmed = confirmed) else it
        }
    }

    fun setExpectedMac(value: String) {
        _uiState.update {
            if (it.step != WizardStep.PREPARE) return@update it
            val isAboutMac = it.error?.code == ErrorCode.INVALID_IDENTITY
            it.copy(expectedMac = value, error = if (isAboutMac) null else it.error)
        }
    }

    fun extract() {
        val state = _uiState.value
        if (!state.canExtract) return
        val expectedMac = try {
            state.expectedMac.trim().ifEmpty { null }?.let(SessionCodec::parseMacAddress)
        } catch (failure: YpsoException) {
            _uiState.update { it.copy(error = failure.toUiError()) }
            return
        }
        launchBusy({ it.copy(step = WizardStep.EXTRACTING, cancelRequested = false) }) {
            try {
                val (summary, file) = guarded { extractAndSave(expectedMac) }
                _uiState.update {
                    it.copy(
                        step = WizardStep.RESULT,
                        isBusy = false,
                        stage = null,
                        summary = summary,
                        savedFile = file,
                        fileDeleted = false,
                    )
                }
            } catch (failure: YpsoException) {
                handleExtractionFailure(failure.toUiError())
            }
        }
    }

    private suspend fun extractAndSave(expectedMac: String?): Pair<SessionSummary, SavedSessionFile> {
        if (_uiState.value.cancelRequested) throw YpsoException(ErrorCode.CANCELLED)
        val session = runner.extract(profile, expectedMac, ::reportStage)
        // A cancel that came too late for the runner must still keep the key out of Downloads.
        val saving = _uiState.updateAndGet {
            if (it.cancelRequested) it else it.copy(stage = ExtractionStage.SAVING_SESSION)
        }
        if (saving.cancelRequested) throw YpsoException(ErrorCode.CANCELLED)
        return session.summary() to fileStore.save(session)
    }

    private suspend fun handleExtractionFailure(error: UiError) {
        if (error.code in RECOVERY_CODES) {
            _uiState.update { it.copy(step = WizardStep.PREFLIGHT, stage = null, error = error) }
            refreshPreflight()
        } else {
            _uiState.update {
                it.copy(step = WizardStep.PREPARE, isBusy = false, stage = null, error = error)
            }
        }
    }

    fun cancelExtraction() {
        val before = _uiState.getAndUpdate {
            if (it.canCancel) it.copy(cancelRequested = true) else it
        }
        if (before.canCancel) runner.cancel()
    }

    fun deleteFile() {
        val state = _uiState.value
        val file = state.savedFile
        if (!state.canDeleteFile || file == null) return
        launchBusy({ it }) {
            try {
                guarded {
                    // Never claim the key is gone while the file can still be there.
                    if (!fileStore.delete(file) && fileStore.exists(file)) {
                        throw YpsoException(ErrorCode.DOWNLOADS_DELETE_FAILED)
                    }
                }
                _uiState.update { it.copy(isBusy = false, fileDeleted = true) }
            } catch (failure: YpsoException) {
                _uiState.update { it.copy(isBusy = false, error = failure.toUiError()) }
            }
        }
    }

    /** Asks for confirmation first if the key file is still in Downloads. */
    fun startOver() {
        val state = _uiState.value
        if (state.step != WizardStep.RESULT || state.isBusy) return
        if (state.savedFile != null && !state.fileDeleted) {
            _uiState.update { it.copy(showStartOverReminder = true) }
        } else {
            reset()
        }
    }

    fun confirmStartOver() {
        val state = _uiState.value
        if (state.showStartOverReminder && !state.isBusy) reset()
    }

    fun dismissStartOver() {
        _uiState.update { it.copy(showStartOverReminder = false) }
    }

    private fun reset() = launchBusy({ WizardUiState() }) { refreshPreflight() }

    override fun onCleared() {
        if (_uiState.value.step == WizardStep.EXTRACTING) runner.cancel()
    }

    /** Ends the current operation. An error that is already shown stays until the next one. */
    private suspend fun refreshPreflight() {
        var status: PreflightStatus? = null
        var error: UiError? = null
        try {
            status = guarded { runner.checkPreflight(profile, ::reportStage) }
        } catch (failure: YpsoException) {
            error = failure.toUiError()
        }
        _uiState.update {
            it.copy(
                isBusy = false,
                isRecovering = false,
                stage = null,
                preflight = status,
                error = it.error ?: error,
            )
        }
    }

    /** [operation] must clear [WizardUiState.isBusy] when it ends. */
    private fun launchBusy(
        prepare: (WizardUiState) -> WizardUiState,
        operation: suspend () -> Unit,
    ) {
        // Set before launching, so that a second tap finds the wizard busy.
        _uiState.update { prepare(it).copy(isBusy = true, stage = null, error = null) }
        viewModelScope.launch { operation() }
    }

    /** Runs [block] in the background. Every failure but our own cancellation is a [YpsoException]. */
    private suspend fun <T> guarded(block: suspend () -> T): T =
        try {
            withContext(ioDispatcher) { block() }
        } catch (failure: YpsoException) {
            throw failure
        } catch (_: Exception) {
            currentCoroutineContext().ensureActive()
            throw YpsoException(ErrorCode.UNEXPECTED)
        }

    /** The runner may call this from any thread. */
    private fun reportStage(stage: ExtractionStage) {
        _uiState.update { if (it.isBusy) it.copy(stage = stage) else it }
    }

    private fun YpsoException.toUiError() = UiError(code, detailCode)
}
