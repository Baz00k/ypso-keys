package io.github.ypsokeys.android.domain

/** Stable error codes shared with the desktop app; see `error-codes.json`. */
enum class ErrorCode(val wireCode: String) {
    AAPS_IDENTITY_MISMATCH("aaps_identity_mismatch"),
    ANDROID_USER("android_user"),
    APP_DATA_DIR("app_data_dir"),
    APP_MISSING("app_missing"),
    APP_NOT_STOPPED("app_not_stopped"),
    BLUETOOTH_STATE("bluetooth_state"),
    CANCELLED("cancelled"),
    CAPTURE_FAILED("capture_failed"),
    CAPTURE_PROTOCOL("capture_protocol"),
    CAPTURE_TIMEOUT("capture_timeout"),
    CLEANUP_FAILED("cleanup_failed"),
    COMMAND_FAILED("command_failed"),
    DOWNLOADS_DELETE_FAILED("downloads_delete_failed"),
    DOWNLOADS_WRITE_FAILED("downloads_write_failed"),
    FILE_READ("file_read"),
    FILE_TOO_LARGE("file_too_large"),
    FILE_WRITE("file_write"),
    FRIDA_DIGEST_UNKNOWN("frida_digest_unknown"),
    FRIDA_DOWNLOAD_CORRUPT("frida_download_corrupt"),
    FRIDA_DOWNLOAD_FAILED("frida_download_failed"),
    FRIDA_INSTALL_VERIFICATION("frida_install_verification"),
    FRIDA_VERSION("frida_version"),
    HELPER_BINARY_MISSING("helper_binary_missing"),
    IDENTITY_REQUIRED("identity_required"),
    INTERRUPTED("interrupted"),
    INVALID_DATE("invalid_date"),
    INVALID_IDENTITY("invalid_identity"),
    INVALID_KEY("invalid_key"),
    INVALID_PROFILE("invalid_profile"),
    INVALID_RECOVERY("invalid_recovery"),
    INVALID_SESSION("invalid_session"),
    INVALID_SOURCE("invalid_source"),
    OUTPUT_EXISTS("output_exists"),
    PREFERENCE_DIGEST("preference_digest"),
    PREFERENCES_CHANGED("preferences_changed"),
    PUMP_MISMATCH("pump_mismatch"),
    RECOVERY_REQUIRED("recovery_required"),
    REMOVE_FAILED("remove_failed"),
    ROOT_REQUIRED("root_required"),
    SERVER_IDENTITY("server_identity"),
    SERVER_STOP("server_stop"),
    TIMEOUT("timeout"),
    TRANSFER_VERIFICATION("transfer_verification"),
    UNEXPECTED("unexpected"),
    UNKNOWN("unknown"),
    UNSUPPORTED_ABI("unsupported_abi"),
    ;

    companion object {
        private val byWireCode = entries.associateBy(ErrorCode::wireCode)

        fun fromWireCode(wireCode: String): ErrorCode? = byWireCode[wireCode]
    }
}

/** Codes that may explain a [ErrorCode.CAPTURE_FAILED]; see `error-codes.json`. */
val KNOWN_EXTRACTION_DETAIL_CODES: Set<String> = setOf(
    "CONTEXT_NOT_READY",
    "BLUETOOTH_NOT_OFF",
    "PREFERENCES_MISSING",
    "KEYSET_MISSING",
    "MASTER_KEY_MISSING",
    "PREFERENCE_READ_FAILED",
    "PREFERENCE_READ_FAILED_context",
    "PREFERENCE_READ_FAILED_bluetooth",
    "PREFERENCE_READ_FAILED_file",
    "PREFERENCE_READ_FAILED_keystore",
    "PREFERENCE_READ_FAILED_classes",
    "PREFERENCE_READ_FAILED_create",
    "PREFERENCE_READ_FAILED_read",
    "PREFERENCE_READ_FAILED_identity",
    "AMBIGUOUS_KEY_RECORD",
    "AMBIGUOUS_PUMP_RECORD",
    "ServerNotRunningError",
    "ProcessNotFoundError",
    "NotSupportedError",
    "TransportError",
    "PermissionDeniedError",
    "RPCException",
    "AttributeError",
)

/**
 * A failure identified only by stable codes. Never pass command output or stored values, and do
 * not attach a cause: parser exceptions quote the input they failed on, which may hold the key.
 *
 * A detail code outside [KNOWN_EXTRACTION_DETAIL_CODES] is replaced by `"unknown"`.
 */
class YpsoException(val code: ErrorCode, detailCode: String? = null) : Exception(code.wireCode) {
    val detailCode: String? =
        detailCode?.let { if (it in KNOWN_EXTRACTION_DETAIL_CODES) it else "unknown" }
}
