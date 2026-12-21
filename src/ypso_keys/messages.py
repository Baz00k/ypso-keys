"""User-facing text for every error code and progress stage.

This is the single place a front end looks up plain-language text. Error codes are
stable identifiers raised by ``ToolError`` (plus a few emitted by the CLI); stage
names are the short strings passed to progress callbacks. Keep wording friendly for
non-technical users and never include secret values or file contents.
"""

from __future__ import annotations

ERRORS: dict[str, str] = {
    "aaps_downloads_missing": (
        "The Downloads folder was not found on the AAPS phone. Unlock the phone, check "
        "that its storage is accessible over USB, and try again."
    ),
    "aaps_identity_mismatch": (
        "The pump serial and Bluetooth address in this session do not belong together, "
        "so AAPS would reject it. Nothing was copied; capture a new session and try again."
    ),
    "aaps_not_debuggable": (
        "This AAPS build does not allow the legacy settings import. Use the normal "
        "copy-to-AAPS option and import the session from inside AAPS instead. No "
        "settings were changed."
    ),
    "aaps_not_ready": (
        "The AAPS phone is not ready to receive the session. Check that AAPS and its "
        "YpsoPump driver are installed, that the phone is unlocked, and that its storage "
        "is writable over USB."
    ),
    "aaps_restarted": (
        "AAPS opened again during the import, so the result could not be confirmed. "
        "Check the AAPS settings before using the pump."
    ),
    "adb_forward": (
        "Could not open a connection to the Frida service on the phone. Reconnect the "
        "USB cable and try again."
    ),
    "adb_missing": (
        "The Android phone tools (adb) could not be found. Install Android "
        "platform-tools on this computer, or point YPSO_KEYS_ADB at the adb program, "
        "then try again."
    ),
    "ambiguous_profile": (
        "More than one CamAPS variant is installed on the source phone. Pick a specific "
        "profile such as camaps-fx-mgdl-v1 or camaps-fx-mmoll-v1 and try again."
    ),
    "android_user": (
        "The phone is using a different Android user profile. Switch the phone to the "
        "main Android user and try again."
    ),
    "app_data_dir": (
        "Could not find the source app's private data folder on the phone. Check that "
        "the app is installed for the main Android user and that root access works."
    ),
    "app_missing": (
        "The selected source app is not installed for the main Android user on the source "
        "phone. Install it, sign in, and try again."
    ),
    "app_not_stopped": (
        "The source app could not be closed on the phone. Close it yourself from the "
        "phone's recent apps and try again."
    ),
    "bluetooth_state": (
        "Could not read or change Bluetooth on the phone. Check that Bluetooth works "
        "in the phone's settings, toggle it yourself if needed, and try again."
    ),
    "cancelled": "Stopped. The phone was put back the way it was.",
    "capture_failed": (
        "Could not read the session from the source app. Make sure the phone is "
        "unlocked, the app is set up with your pump, and Frida matches the phone."
    ),
    "capture_protocol": (
        "The extraction helper sent an unexpected response. Update the tool and try "
        "again, or run doctor to check the setup."
    ),
    "capture_timeout": (
        "Reading the session from the source app took too long. Keep the phone "
        "unlocked and the screen on, then try again."
    ),
    "cleanup_failed": (
        "Some cleanup steps did not finish. Stop the source app, check that Bluetooth "
        "is back to its original state on the phone, and use recover for the source phone."
    ),
    "command_failed": (
        "A phone command failed. Check the USB cable and connection, then run doctor "
        "for more details."
    ),
    "dependency_missing": (
        "A required program is missing on this computer. Reinstall the tool or make "
        "sure its requirements are installed, then try again."
    ),
    "device_busy": (
        "This phone is already being used by another ypso-keys operation. Wait for it "
        "to finish and try again."
    ),
    "device_unavailable": (
        "The selected phone is not connected or has not allowed this computer to talk "
        "to it. Connect it by USB, unlock it, tap Allow on the debugging prompt, and "
        "try again."
    ),
    "file_permissions": (
        "A file is not safe to use: it must be a regular file owned by you with no "
        "access for other users. Check the file and its permissions, then try again."
    ),
    "file_read": (
        "A required file could not be read. Check that the file exists and that you "
        "have permission to open it."
    ),
    "file_too_large": (
        "The file is larger than this tool allows. Check that you chose the right file."
    ),
    "file_write": (
        "Could not save a file on this computer. Check that the folder exists and that "
        "you have permission to write to it."
    ),
    "frida_digest_unknown": (
        "This Frida version and phone type are not supported by the installer. Use a "
        "supported Frida version or install Frida server yourself."
    ),
    "frida_download_corrupt": (
        "The Frida server download was damaged or did not pass its safety check. Try "
        "the download again, or choose an official .xz file you downloaded yourself."
    ),
    "frida_download_failed": (
        "Could not download Frida server. Check the internet connection and try again, "
        "or choose a downloaded .xz file instead."
    ),
    "frida_file_unverifiable": (
        "That file cannot be checked for safety. Choose the official frida-server .xz "
        "download instead of an unpacked file."
    ),
    "frida_install_verification": (
        "Could not confirm that Frida server was installed correctly on the phone. "
        "Check that root access works, that the phone's storage is not full, and try again."
    ),
    "frida_port_busy": (
        "The Frida service port on the phone is already in use by another program. "
        "Restart the phone or stop the other Frida server, then try again."
    ),
    "frida_start": (
        "The Frida service did not start on the phone. Check that root access works, "
        "restart the phone if needed, and try again."
    ),
    "frida_version": (
        "The Frida server on the phone does not match the version this tool needs. "
        "Install the matching Frida server first, then try again."
    ),
    "identity_required": (
        "This profile needs the pump serial number and Bluetooth address to be given. "
        "Use the built-in mylife profile or provide both pump details."
    ),
    "import_verification": (
        "The AAPS settings could not be confirmed after writing them. AAPS is still "
        "closed and the original settings backup is safe; check AAPS before using the pump."
    ),
    "interrupted": (
        "The operation stopped before it finished. Use recover for the source phone if "
        "it was interrupted while reading."
    ),
    "invalid_date": (
        "The session has an invalid date. Capture a new session from the mylife App and try again."
    ),
    "invalid_identity": (
        "The pump Bluetooth address is not in the expected format. Check the pump "
        "address and try again."
    ),
    "invalid_key": (
        "The session data does not contain a valid session value. Read the session "
        "again from the mylife App and check that it is signed in to the right pump."
    ),
    "invalid_package": (
        "The AAPS app name is not valid. Check the app name setting and try again."
    ),
    "invalid_preferences": (
        "The AAPS settings file is damaged or contains duplicate entries. Restore or "
        "repair the AAPS settings before trying again."
    ),
    "invalid_preferences_name": (
        "The AAPS settings name is not valid. Check the settings name and try again."
    ),
    "invalid_profile": (
        "The profile file does not match the expected format. Check the profile file "
        "or use the built-in mylife profile."
    ),
    "invalid_recovery": (
        "The saved recovery information is damaged and has been kept for inspection. "
        "Check the phone's state and clean it up manually."
    ),
    "invalid_remote_dir": (
        "The folder on the AAPS phone is not valid. Use an absolute folder path "
        "without '..' and try again."
    ),
    "invalid_remote_name": (
        "The file name on the AAPS phone is not valid. Choose a simple name with "
        "letters, digits, dots, dashes or underscores."
    ),
    "invalid_serial": (
        "The phone identifier is not valid. Pick a phone from the device list instead "
        "of typing its identifier yourself."
    ),
    "invalid_server": (
        "The Frida server path on the phone is not valid. Use an absolute path to an "
        "executable file on the phone."
    ),
    "invalid_session": (
        "The session file is not in the expected format. Choose a session file created "
        "by this tool, or capture a new one."
    ),
    "invalid_source": (
        "The session read from the mylife App is missing details or has an unexpected "
        "format. Capture again and check that the mylife App is set up correctly."
    ),
    "output_directory": (
        "The folder for the new session file does not exist. Create the folder first "
        "or choose a different location."
    ),
    "output_exists": (
        "A file with that name already exists. Choose a different name or remove the "
        "old file first."
    ),
    "preference_digest": (
        "Could not fingerprint the mylife App's stored data on the phone. Check that "
        "root access works and that the mylife App is set up, then try again."
    ),
    "preferences_changed": (
        "The mylife App's stored data changed while it was being read, so no session "
        "was saved. Close the app, check the pump is connected, and try again."
    ),
    "pump_mismatch": (
        "The pump found in the mylife App does not match the pump you expected. Check "
        "the pump address and try again."
    ),
    "recovery_required": (
        "An earlier reading did not finish cleanly. Use recover for the source phone "
        "first, then try again."
    ),
    "remove_failed": (
        "Could not delete the session copy from the AAPS phone. Connect the phone and "
        "delete the file from Downloads yourself."
    ),
    "root_required": (
        "Root access is needed on the source phone. Unlock the phone and approve the "
        "root prompt for Shell in your root app, then try again."
    ),
    "server_identity": (
        "A Frida server process was found that this tool did not start, so it was left "
        "alone. Restart the phone or stop the other Frida server yourself, then try again."
    ),
    "server_stop": (
        "The Frida server on the phone did not stop. Restart the phone, then use "
        "recover for the source phone."
    ),
    "state_permissions": (
        "The tool's own folder is not secure. Check that it is a real folder owned by "
        "you and readable only by you, or choose another folder."
    ),
    "timeout": (
        "The phone did not respond in time. Check the USB cable and connection, keep "
        "the phone unlocked, and try again."
    ),
    "transfer_verification": (
        "The copied session file on the AAPS phone did not match the original. Delete "
        "the copy from Downloads and try again."
    ),
    "unknown": (
        "Something went wrong that this tool does not recognise. Run doctor to check "
        "the setup and try again."
    ),
    "unexpected": (
        "Something went wrong unexpectedly. Use recover for the source phone if "
        "needed, then run doctor to check the setup."
    ),
    "unsupported_abi": (
        "This phone's processor type is not supported for the Frida install. Install "
        "Frida server yourself and pass its path."
    ),
    "usage": "The command or options are not valid. Check the help text and try again.",
}

STAGES: dict[str, str] = {
    "bluetooth_off": "Turning Bluetooth off on the source phone",
    "cancelling": "Stopping and putting the phone back to normal",
    "checking": "Checking Frida server on the phone",
    "checking_source": "Checking the source phone",
    "cleaning_up": "Putting the source phone back to normal",
    "copying_to_aaps": "Copying the session to the AAPS phone",
    "downloading": "Downloading Frida server",
    "installing_frida": "Installing Frida server on the source phone",
    "pushing": "Copying Frida server to the phone",
    "reading_key": "Reading the session from the source app",
    "saving_session": "Saving the session file",
    "starting_frida": "Starting the Frida service",
    "stopping_app": "Closing the source app",
    "verifying": "Checking the installed Frida server",
    "waiting_for_root": "Waiting for root access. If the phone shows a root prompt, tap Allow",
}

# Codes in ``check_source``/``check_target`` ``next_steps``, in the order to fix them.
NEXT_STEPS: dict[str, str] = {
    "connect_phone": (
        "Connect the phone with a USB cable, unlock it and allow USB debugging when asked."
    ),
    "root": (
        "This phone has no root access for the computer. Root the phone, or open Magisk, "
        "KernelSU or APatch and allow root for Shell, then check again."
    ),
    "frida": "Install Frida server on this phone. The app downloads and checks it for you.",
    "mylife": "Install the mylife App on this phone and sign in so it holds the pump's key.",
    "camaps": "Install CamAPS FX on this phone and connect your pump so it holds the pump's key.",
    "aaps": "Install AAPS with the YpsoPump driver on this phone.",
    "download_folder": (
        "The Download folder on this phone cannot be written over USB. Unlock the phone "
        "and check its storage."
    ),
}


def error_text(code: str) -> str:
    """Return plain-language text for an error code, or a generic fallback."""
    return ERRORS.get(code, ERRORS["unknown"])


def next_step_text(step: str) -> str:
    return NEXT_STEPS.get(step, ERRORS["unknown"])


def stage_text(stage: str) -> str:
    """Return plain-language text for a progress stage, or a readable fallback."""
    return STAGES.get(stage, stage.replace("_", " ").capitalize())
