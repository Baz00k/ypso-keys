package io.github.ypsokeys.android.ui

import androidx.annotation.StringRes
import io.github.ypsokeys.android.R
import io.github.ypsokeys.android.domain.BuiltInProfiles
import io.github.ypsokeys.android.domain.ErrorCode
import io.github.ypsokeys.android.domain.ExtractionStage

/**
 * Plain-language text for every error code and progress stage. Both `when`s are exhaustive on
 * purpose: a new entry without text does not compile.
 */
object ErrorMessages {
    @StringRes
    fun messageRes(code: ErrorCode): Int = when (code) {
        ErrorCode.AAPS_IDENTITY_MISMATCH -> R.string.error_aaps_identity_mismatch
        ErrorCode.ANDROID_USER -> R.string.error_android_user
        ErrorCode.APP_DATA_DIR -> R.string.error_app_data_dir
        ErrorCode.APP_MISSING -> R.string.error_app_missing
        ErrorCode.APP_NOT_STOPPED -> R.string.error_app_not_stopped
        ErrorCode.BLUETOOTH_STATE -> R.string.error_bluetooth_state
        ErrorCode.CANCELLED -> R.string.error_cancelled
        ErrorCode.CAPTURE_FAILED -> R.string.error_capture_failed
        ErrorCode.CAPTURE_PROTOCOL -> R.string.error_capture_protocol
        ErrorCode.CAPTURE_TIMEOUT -> R.string.error_capture_timeout
        ErrorCode.CLEANUP_FAILED -> R.string.error_cleanup_failed
        ErrorCode.COMMAND_FAILED -> R.string.error_command_failed
        ErrorCode.DOWNLOADS_DELETE_FAILED -> R.string.error_downloads_delete_failed
        ErrorCode.DOWNLOADS_WRITE_FAILED -> R.string.error_downloads_write_failed
        ErrorCode.FILE_READ -> R.string.error_file_read
        ErrorCode.FILE_TOO_LARGE -> R.string.error_file_too_large
        ErrorCode.FILE_WRITE -> R.string.error_file_write
        ErrorCode.FRIDA_DIGEST_UNKNOWN -> R.string.error_frida_digest_unknown
        ErrorCode.FRIDA_DOWNLOAD_CORRUPT -> R.string.error_frida_download_corrupt
        ErrorCode.FRIDA_DOWNLOAD_FAILED -> R.string.error_frida_download_failed
        ErrorCode.FRIDA_INSTALL_VERIFICATION -> R.string.error_frida_install_verification
        ErrorCode.FRIDA_VERSION -> R.string.error_frida_version
        ErrorCode.HELPER_BINARY_MISSING -> R.string.error_helper_binary_missing
        ErrorCode.IDENTITY_REQUIRED -> R.string.error_identity_required
        ErrorCode.INTERRUPTED -> R.string.error_interrupted
        ErrorCode.INVALID_DATE -> R.string.error_invalid_date
        ErrorCode.INVALID_IDENTITY -> R.string.error_invalid_identity
        ErrorCode.INVALID_KEY -> R.string.error_invalid_key
        ErrorCode.INVALID_PROFILE -> R.string.error_invalid_profile
        ErrorCode.INVALID_RECOVERY -> R.string.error_invalid_recovery
        ErrorCode.INVALID_SESSION -> R.string.error_invalid_session
        ErrorCode.INVALID_SOURCE -> R.string.error_invalid_source
        ErrorCode.OUTPUT_EXISTS -> R.string.error_output_exists
        ErrorCode.PREFERENCE_DIGEST -> R.string.error_preference_digest
        ErrorCode.PREFERENCES_CHANGED -> R.string.error_preferences_changed
        ErrorCode.PUMP_MISMATCH -> R.string.error_pump_mismatch
        ErrorCode.RECOVERY_REQUIRED -> R.string.error_recovery_required
        ErrorCode.REMOVE_FAILED -> R.string.error_remove_failed
        ErrorCode.ROOT_REQUIRED -> R.string.error_root_required
        ErrorCode.SERVER_IDENTITY -> R.string.error_server_identity
        ErrorCode.SERVER_STOP -> R.string.error_server_stop
        ErrorCode.TIMEOUT -> R.string.error_timeout
        ErrorCode.TRANSFER_VERIFICATION -> R.string.error_transfer_verification
        ErrorCode.UNEXPECTED -> R.string.error_unexpected
        ErrorCode.UNKNOWN -> R.string.error_unknown
        ErrorCode.UNSUPPORTED_ABI -> R.string.error_unsupported_abi
    }

    @StringRes
    fun stageRes(stage: ExtractionStage): Int = when (stage) {
        ExtractionStage.WAITING_FOR_ROOT -> R.string.stage_waiting_for_root
        ExtractionStage.CHECKING_SOURCE -> R.string.stage_checking_source
        ExtractionStage.STOPPING_APP -> R.string.stage_stopping_app
        ExtractionStage.BLUETOOTH_OFF -> R.string.stage_bluetooth_off
        ExtractionStage.STARTING_HELPER -> R.string.stage_starting_helper
        ExtractionStage.READING_KEY -> R.string.stage_reading_key
        ExtractionStage.CLEANING_UP -> R.string.stage_cleaning_up
        ExtractionStage.SAVING_SESSION -> R.string.stage_saving_session
    }

    @StringRes
    fun profileNameRes(profileId: String): Int = when (profileId) {
        BuiltInProfiles.MYLIFE_ID -> R.string.source_mylife
        BuiltInProfiles.CAMAPS_FX_MGDL_ID -> R.string.source_camaps_fx_mgdl
        BuiltInProfiles.CAMAPS_FX_MMOLL_ID -> R.string.source_camaps_fx_mmoll
        BuiltInProfiles.CAMAPS_FX_MMOLL_CA_ID -> R.string.source_camaps_fx_mmoll_ca
        BuiltInProfiles.CAMAPS_HX_MGDL_ID -> R.string.source_camaps_hx_mgdl
        BuiltInProfiles.CAMAPS_HX_MMOLL_ID -> R.string.source_camaps_hx_mmoll
        else -> R.string.source_app_generic
    }
}
