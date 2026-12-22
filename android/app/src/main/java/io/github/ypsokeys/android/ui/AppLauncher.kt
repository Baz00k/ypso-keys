package io.github.ypsokeys.android.ui

import android.app.DownloadManager
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent

internal const val AAPS_PACKAGE = "info.nightscout.androidaps"

/** Opens other apps. Each function returns false if nothing could be opened. */
interface AppLauncher {
    fun openApp(packageName: String): Boolean

    fun openDownloads(): Boolean
}

class AndroidAppLauncher(private val context: Context) : AppLauncher {
    override fun openApp(packageName: String): Boolean {
        val intent = context.packageManager.getLaunchIntentForPackage(packageName) ?: return false
        return start(intent)
    }

    override fun openDownloads(): Boolean =
        start(Intent(DownloadManager.ACTION_VIEW_DOWNLOADS)) ||
            // Some phones have no Downloads screen; the system file picker shows the folder too.
            start(
                Intent(Intent.ACTION_GET_CONTENT)
                    .addCategory(Intent.CATEGORY_OPENABLE)
                    .setType("*/*"),
            )

    private fun start(intent: Intent): Boolean =
        try {
            context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            true
        } catch (_: ActivityNotFoundException) {
            false
        } catch (_: SecurityException) {
            false
        }
}
