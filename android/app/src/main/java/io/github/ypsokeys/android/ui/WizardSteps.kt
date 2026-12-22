package io.github.ypsokeys.android.ui

import androidx.annotation.StringRes
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Error
import androidx.compose.material.icons.filled.ExpandLess
import androidx.compose.material.icons.filled.ExpandMore
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material.icons.outlined.DeleteForever
import androidx.compose.material.icons.outlined.Download
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.WarningAmber
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import io.github.ypsokeys.android.R
import io.github.ypsokeys.android.domain.ErrorCode
import io.github.ypsokeys.android.domain.PreflightStatus
import io.github.ypsokeys.android.domain.RecoveryResult
import io.github.ypsokeys.android.domain.SessionSummary
import io.github.ypsokeys.android.ui.theme.statusColors
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle

@Composable
internal fun PreflightStep(
    state: WizardUiState,
    onCheckAgain: () -> Unit,
    onRecover: () -> Unit,
    onContinue: () -> Unit,
) {
    StepHeading(R.string.preflight_title)
    BodyText(R.string.preflight_intro)
    // The recovery card already says what this error says.
    state.error
        ?.takeUnless { it.code == ErrorCode.RECOVERY_REQUIRED && state.needsRecovery }
        ?.let { ErrorCard(it) }
    if (state.needsRecovery && !state.isRecovering) {
        WizardCard(
            title = stringResource(R.string.recovery_title),
            icon = Icons.Outlined.WarningAmber,
            containerColor = MaterialTheme.statusColors.warningContainer,
            contentColor = MaterialTheme.statusColors.onWarningContainer,
        ) {
            BodyText(R.string.recovery_body)
            PrimaryButton(R.string.recovery_action, onRecover, enabled = !state.isBusy)
        }
    }
    if (!state.isBusy) state.recoveryResult?.let { RecoveryResultCard(it) }
    WizardCard(title = stringResource(R.string.preflight_checks_title)) {
        if (state.isBusy) {
            val fallback =
                if (state.isRecovering) R.string.recovery_running else R.string.preflight_checking
            ProgressRow(stringResource(state.stage?.let(ErrorMessages::stageRes) ?: fallback))
        }
        state.preflight?.let { PreflightChecks(it) }
        SecondaryButton(R.string.action_check_again, onCheckAgain, enabled = !state.isBusy)
    }
    PrimaryButton(R.string.action_continue, onContinue, enabled = state.canContinue)
}

@Composable
private fun RecoveryResultCard(result: RecoveryResult) {
    WizardCard(
        title = stringResource(R.string.recovery_done_title),
        icon = Icons.Outlined.CheckCircle,
        containerColor = MaterialTheme.statusColors.successContainer,
        contentColor = MaterialTheme.statusColors.onSuccessContainer,
        modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite },
    ) {
        BodyText(
            when {
                !result.recovered -> R.string.recovery_not_needed
                result.sourceAppStopped && result.bluetoothRestored ->
                    R.string.recovery_done_bluetooth_restored
                else -> R.string.recovery_done_check_bluetooth
            },
        )
    }
}

@Composable
private fun PreflightChecks(status: PreflightStatus) {
    CheckRow(status.isArm64, R.string.check_arm64, R.string.check_arm64_help)
    CheckRow(status.isMainUser, R.string.check_main_user, R.string.check_main_user_help)
    CheckRow(
        status.hasElevatedAccess,
        R.string.check_elevated_access,
        R.string.check_elevated_access_help,
    )
    CheckRow(status.helperReady, R.string.check_helper, R.string.check_helper_help)
    CheckRow(status.mylifeInstalled, R.string.check_mylife, R.string.check_mylife_help)
    CheckRow(
        status.aapsInstalled,
        R.string.check_aaps,
        R.string.check_aaps_help,
        optional = true,
    )
}

/** Shows [help] only when the check did not pass. */
@Composable
private fun CheckRow(
    passed: Boolean,
    @StringRes label: Int,
    @StringRes help: Int,
    optional: Boolean = false,
) {
    Row(
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        modifier = Modifier
            .fillMaxWidth()
            .semantics(mergeDescendants = true) {},
    ) {
        when {
            passed -> Icon(
                Icons.Filled.CheckCircle,
                contentDescription = stringResource(R.string.check_passed),
                tint = MaterialTheme.statusColors.success,
            )
            optional -> Icon(
                Icons.Outlined.Info,
                contentDescription = stringResource(R.string.check_optional),
                tint = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            else -> Icon(
                Icons.Filled.Error,
                contentDescription = stringResource(R.string.check_failed),
                tint = MaterialTheme.colorScheme.error,
            )
        }
        Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(stringResource(label), style = MaterialTheme.typography.bodyLarge)
            if (optional) {
                Text(
                    stringResource(R.string.check_optional),
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            if (!passed) {
                Text(
                    stringResource(help),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

@Composable
internal fun PrepareStep(
    state: WizardUiState,
    onOpenAaps: () -> Unit,
    onOpenMylife: () -> Unit,
    onConfirmedChange: (Boolean) -> Unit,
    onExpectedMacChange: (String) -> Unit,
    onBack: () -> Unit,
    onExtract: () -> Unit,
) {
    val macError = state.error?.code == ErrorCode.INVALID_IDENTITY && state.expectedMac.isNotBlank()
    StepHeading(R.string.prepare_title)
    if (!macError) state.error?.let { ErrorCard(it) }
    BodyText(R.string.prepare_intro)
    WizardCard(title = stringResource(R.string.prepare_aaps_title)) {
        BodyText(R.string.prepare_aaps_body)
        if (state.aapsInstalled) {
            SecondaryButton(R.string.action_open_aaps, onOpenAaps)
        } else {
            BodyText(R.string.prepare_aaps_missing)
        }
    }
    WizardCard(title = stringResource(R.string.prepare_mylife_title)) {
        BodyText(R.string.prepare_mylife_body)
        SecondaryButton(R.string.action_open_mylife, onOpenMylife)
        Text(
            stringResource(R.string.prepare_mylife_note),
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
    AdvancedSection(state.expectedMac, macError, onExpectedMacChange)
    Row(
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier
            .fillMaxWidth()
            .toggleable(
                value = state.prepareConfirmed,
                role = Role.Checkbox,
                onValueChange = onConfirmedChange,
            )
            .heightIn(min = 56.dp)
            .padding(vertical = 8.dp),
    ) {
        Checkbox(checked = state.prepareConfirmed, onCheckedChange = null)
        Text(stringResource(R.string.prepare_confirm), style = MaterialTheme.typography.bodyLarge)
    }
    PrimaryButton(R.string.prepare_extract, onExtract, enabled = state.canExtract)
    SecondaryButton(R.string.action_back, onBack, enabled = !state.isBusy)
}

@Composable
private fun AdvancedSection(expectedMac: String, isError: Boolean, onChange: (String) -> Unit) {
    var opened by rememberSaveable { mutableStateOf(expectedMac.isNotEmpty()) }
    val expanded = opened || isError
    val description = stringResource(
        if (expanded) R.string.prepare_advanced_expanded else R.string.prepare_advanced_collapsed,
    )
    Column {
        Row(
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
            modifier = Modifier
                .fillMaxWidth()
                .clickable(role = Role.Button) { opened = !expanded }
                .semantics { stateDescription = description }
                .heightIn(min = 48.dp),
        ) {
            Text(
                stringResource(R.string.prepare_advanced),
                style = MaterialTheme.typography.titleSmall,
            )
            Icon(
                if (expanded) Icons.Filled.ExpandLess else Icons.Filled.ExpandMore,
                contentDescription = null,
            )
        }
        AnimatedVisibility(expanded) {
            OutlinedTextField(
                value = expectedMac,
                onValueChange = onChange,
                label = { Text(stringResource(R.string.prepare_expected_mac_label)) },
                supportingText = {
                    Text(
                        stringResource(
                            if (isError) {
                                ErrorMessages.messageRes(ErrorCode.INVALID_IDENTITY)
                            } else {
                                R.string.prepare_expected_mac_help
                            },
                        ),
                    )
                },
                isError = isError,
                singleLine = true,
                keyboardOptions = KeyboardOptions(
                    capitalization = KeyboardCapitalization.Characters,
                    autoCorrectEnabled = false,
                    keyboardType = KeyboardType.Ascii,
                ),
                modifier = Modifier.fillMaxWidth(),
            )
        }
    }
}

@Composable
internal fun ExtractingStep(state: WizardUiState, onCancel: () -> Unit) {
    StepHeading(R.string.extracting_title)
    WizardCard {
        Column(
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(24.dp),
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 16.dp),
        ) {
            CircularProgressIndicator(modifier = Modifier.size(64.dp), strokeWidth = 6.dp)
            Text(
                text = stringResource(
                    when {
                        state.cancelRequested -> R.string.extracting_cancelling
                        else -> state.stage?.let(ErrorMessages::stageRes)
                            ?: R.string.extracting_starting
                    },
                ),
                style = MaterialTheme.typography.titleMedium,
                textAlign = TextAlign.Center,
                modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite },
            )
        }
    }
    BodyText(R.string.extracting_bluetooth_note)
    SecondaryButton(R.string.extracting_cancel, onCancel, enabled = state.canCancel)
}

@Composable
internal fun ResultStep(
    state: WizardUiState,
    onOpenAaps: () -> Unit,
    onOpenDownloads: () -> Unit,
    onDelete: () -> Unit,
    onStartOver: () -> Unit,
) {
    StepHeading(R.string.result_title)
    if (state.keyExpired) {
        WizardCard(
            title = stringResource(R.string.result_expired_title),
            icon = Icons.Outlined.WarningAmber,
            containerColor = MaterialTheme.statusColors.warningContainer,
            contentColor = MaterialTheme.statusColors.onWarningContainer,
        ) {
            BodyText(R.string.result_expired_body)
        }
    }
    state.summary?.let { SummaryCard(it, state.savedFile?.displayName) }
    WizardCard(
        title = stringResource(R.string.result_import_title),
        icon = Icons.Outlined.Download,
    ) {
        BodyText(R.string.result_import_body)
        if (state.aapsInstalled) PrimaryButton(R.string.action_open_aaps, onOpenAaps)
        SecondaryButton(R.string.action_open_downloads, onOpenDownloads)
    }
    if (state.fileDeleted) {
        WizardCard(
            title = stringResource(R.string.result_deleted_title),
            icon = Icons.Outlined.CheckCircle,
            containerColor = MaterialTheme.statusColors.successContainer,
            contentColor = MaterialTheme.statusColors.onSuccessContainer,
            modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite },
        ) {
            BodyText(R.string.result_deleted_body)
        }
    } else {
        WizardCard(
            title = stringResource(R.string.result_cleanup_title),
            icon = Icons.Outlined.DeleteForever,
            containerColor = MaterialTheme.statusColors.warningContainer,
            contentColor = MaterialTheme.statusColors.onWarningContainer,
        ) {
            BodyText(R.string.result_cleanup_body)
            if (state.isBusy) ProgressRow(stringResource(R.string.result_deleting))
            PrimaryButton(R.string.result_delete, onDelete, enabled = state.canDeleteFile)
        }
        // Next to the button it belongs to, as the top of the screen may be out of view.
        state.error?.let { ErrorCard(it) }
    }
    SecondaryButton(R.string.result_start_over, onStartOver, enabled = !state.isBusy)
}

@Composable
private fun SummaryCard(summary: SessionSummary, fileName: String?) {
    WizardCard(
        title = stringResource(R.string.result_summary_title),
        icon = Icons.Outlined.CheckCircle,
    ) {
        SummaryRow(R.string.result_pump_serial, summary.pumpSerial)
        SummaryRow(R.string.result_pump_mac, summary.pumpMac, monospace = true)
        SummaryRow(R.string.result_fingerprint, summary.keyFingerprint, monospace = true)
        SummaryRow(R.string.result_created, formatTime(summary.createdAt))
        SummaryRow(R.string.result_expires, formatTime(summary.expiresAt))
        if (fileName != null) SummaryRow(R.string.result_file, fileName)
    }
}

@Composable
private fun SummaryRow(@StringRes label: Int, value: String, monospace: Boolean = false) {
    Column(modifier = Modifier.semantics(mergeDescendants = true) {}) {
        Text(
            stringResource(label),
            style = MaterialTheme.typography.labelMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Text(
            value,
            style = MaterialTheme.typography.bodyLarge,
            fontFamily = if (monospace) FontFamily.Monospace else null,
        )
    }
}

/** Local date and time in the user's own format. */
@Composable
private fun formatTime(instant: Instant): String {
    val locale = LocalConfiguration.current.locales[0]
    return remember(instant, locale) {
        DateTimeFormatter.ofLocalizedDateTime(FormatStyle.MEDIUM, FormatStyle.SHORT)
            .withLocale(locale)
            .withZone(ZoneId.systemDefault())
            .format(instant)
    }
}

@Composable
internal fun StartOverReminder(fileName: String, onConfirm: () -> Unit, onDismiss: () -> Unit) {
    AlertDialog(
        onDismissRequest = onDismiss,
        icon = { Icon(Icons.Outlined.WarningAmber, contentDescription = null) },
        title = { Text(stringResource(R.string.start_over_reminder_title)) },
        text = { Text(stringResource(R.string.start_over_reminder_body, fileName)) },
        confirmButton = {
            TextButton(onClick = onDismiss) {
                Text(stringResource(R.string.start_over_reminder_keep))
            }
        },
        dismissButton = {
            TextButton(onClick = onConfirm) {
                Text(stringResource(R.string.start_over_reminder_confirm))
            }
        },
    )
}
