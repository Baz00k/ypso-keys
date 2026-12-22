package io.github.ypsokeys.android

import android.content.Context
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import io.github.ypsokeys.android.domain.BuiltInProfiles
import io.github.ypsokeys.android.domain.FileRecoveryJournalStore
import io.github.ypsokeys.android.domain.SourceProfile
import io.github.ypsokeys.android.domain.SourceProfileParser
import io.github.ypsokeys.android.runtime.AndroidRootShell
import io.github.ypsokeys.android.runtime.FridaBinaryManager
import io.github.ypsokeys.android.runtime.FridaInjectRunner
import io.github.ypsokeys.android.storage.MediaStoreSessionFileStore
import io.github.ypsokeys.android.ui.AndroidAppLauncher
import io.github.ypsokeys.android.ui.WizardViewModel
import io.github.ypsokeys.android.ui.YpsoKeysApp
import java.io.File

class MainActivity : ComponentActivity() {

    private val viewModel: WizardViewModel by viewModels {
        WizardViewModelFactory(applicationContext)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        val launcher = AndroidAppLauncher(this)
        setContent {
            YpsoKeysApp(viewModel = viewModel, appLauncher = launcher)
        }
    }
}

private class WizardViewModelFactory(
    private val appContext: Context,
) : ViewModelProvider.Factory {
    override fun <T : ViewModel> create(modelClass: Class<T>): T {
        if (!modelClass.isAssignableFrom(WizardViewModel::class.java)) {
            throw IllegalArgumentException("Unsupported ViewModel class")
        }
        val profiles = loadBundledProfiles(appContext)
        val shell = AndroidRootShell()
        val journal = FileRecoveryJournalStore(File(appContext.filesDir, "recovery.json"))
        val binaryManager = FridaBinaryManager(appContext)
        val runner = FridaInjectRunner(
            context = appContext,
            shell = shell,
            journalStore = journal,
            binaryManager = binaryManager,
        )
        val fileStore = MediaStoreSessionFileStore(appContext)
        @Suppress("UNCHECKED_CAST")
        return WizardViewModel(
            runner = runner,
            fileStore = fileStore,
            profiles = profiles,
        ) as T
    }

    private fun loadBundledProfiles(context: Context): List<SourceProfile> =
        BuiltInProfiles.ORDERED_IDS.map { id ->
            val text = context.assets.open("profiles/$id.json")
                .bufferedReader(Charsets.UTF_8)
                .use { it.readText() }
            SourceProfileParser.parse(text)
        }
}
