package io.github.ypsokeys.android.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.ypsokeys.android.R
import io.github.ypsokeys.android.ui.theme.YpsoKeysTheme
import kotlinx.coroutines.launch

@Composable
fun YpsoKeysApp(viewModel: WizardViewModel, appLauncher: AppLauncher) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    YpsoKeysTheme {
        KeepScreenOn(state.keepScreenOn)
        WizardBackHandler(state, viewModel)
        WizardScreen(state, viewModel, appLauncher)
    }
}

@Composable
private fun KeepScreenOn(enabled: Boolean) {
    val view = LocalView.current
    DisposableEffect(view, enabled) {
        view.keepScreenOn = enabled
        onDispose { view.keepScreenOn = false }
    }
}

/**
 * Going back must not close the app during a reading, nor lose track of a key file that is still
 * in Downloads.
 */
@Composable
private fun WizardBackHandler(state: WizardUiState, viewModel: WizardViewModel) {
    val leavesApp = state.step == WizardStep.PREFLIGHT ||
        state.step == WizardStep.RESULT && state.fileDeleted
    BackHandler(enabled = !leavesApp) {
        when (state.step) {
            WizardStep.PREPARE -> viewModel.backToPreflight()
            WizardStep.RESULT -> viewModel.startOver()
            WizardStep.PREFLIGHT, WizardStep.EXTRACTING -> Unit
        }
    }
}

@Composable
private fun WizardScreen(
    state: WizardUiState,
    viewModel: WizardViewModel,
    appLauncher: AppLauncher,
) {
    val snackbar = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    val openAppFailed = stringResource(R.string.open_app_failed)
    val openDownloadsFailed = stringResource(R.string.open_downloads_failed)

    fun openApp(packageName: String) {
        if (!appLauncher.openApp(packageName)) {
            scope.launch { snackbar.showSnackbar(openAppFailed) }
        }
    }

    fun openDownloads() {
        if (!appLauncher.openDownloads()) {
            scope.launch { snackbar.showSnackbar(openDownloadsFailed) }
        }
    }

    Scaffold(
        topBar = { WizardTopBar(state.step) },
        snackbarHost = { SnackbarHost(snackbar) },
    ) { innerPadding ->
        Box(
            contentAlignment = Alignment.TopCenter,
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .consumeWindowInsets(innerPadding)
                .imePadding(),
        ) {
            // Each step starts at its top, where the heading and any error are.
            key(state.step) {
                Column(
                    verticalArrangement = Arrangement.spacedBy(16.dp),
                    modifier = Modifier
                        .fillMaxSize()
                        .verticalScroll(rememberScrollState())
                        .widthIn(max = 640.dp)
                        .padding(horizontal = 20.dp, vertical = 24.dp),
                ) {
                    when (state.step) {
                        WizardStep.PREFLIGHT -> PreflightStep(
                            state = state,
                            onSelectProfile = viewModel::selectProfile,
                            onCheckAgain = viewModel::checkAgain,
                            onRecover = viewModel::recover,
                            onContinue = viewModel::continueToPrepare,
                        )
                        WizardStep.PREPARE -> PrepareStep(
                            state = state,
                            onOpenAaps = { openApp(AAPS_PACKAGE) },
                            onOpenSourceApp = { openApp(viewModel.sourcePackageName) },
                            onConfirmedChange = viewModel::setPrepareConfirmed,
                            onExpectedMacChange = viewModel::setExpectedMac,
                            onBack = viewModel::backToPreflight,
                            onExtract = viewModel::extract,
                        )
                        WizardStep.EXTRACTING ->
                            ExtractingStep(state, onCancel = viewModel::cancelExtraction)
                        WizardStep.RESULT -> ResultStep(
                            state = state,
                            onOpenAaps = { openApp(AAPS_PACKAGE) },
                            onOpenDownloads = ::openDownloads,
                            onDelete = viewModel::deleteFile,
                            onStartOver = viewModel::startOver,
                        )
                    }
                }
            }
        }
    }

    if (state.showStartOverReminder) {
        StartOverReminder(
            fileName = state.savedFile?.displayName.orEmpty(),
            onConfirm = viewModel::confirmStartOver,
            onDismiss = viewModel::dismissStartOver,
        )
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun WizardTopBar(step: WizardStep) {
    val number = step.ordinal + 1
    val total = WizardStep.entries.size
    Column {
        TopAppBar(
            title = {
                Column {
                    Text(stringResource(R.string.app_name))
                    Text(
                        stringResource(R.string.step_indicator, number, total),
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            },
        )
        LinearProgressIndicator(
            progress = { number.toFloat() / total },
            // The text above already says which step this is.
            modifier = Modifier
                .fillMaxWidth()
                .clearAndSetSemantics {},
        )
    }
}
