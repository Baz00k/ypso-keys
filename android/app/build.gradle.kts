import java.io.FileOutputStream
import java.net.URI
import java.security.MessageDigest
import javax.inject.Inject

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
}

// The desktop and Android apps share one version, one agent and one set of contract files.
val sharedSourceDir: File = rootProject.file("../src/ypso_keys")
val sharedDataDir: File = sharedSourceDir.resolve("data")
val sharedFixturesDir: File = rootProject.file("../shared/fixtures")

val projectVersion: String =
    providers.fileContents(rootProject.layout.projectDirectory.file("../pyproject.toml")).asText
        .map { text ->
            Regex("""(?m)^version = "([^"]+)"$""").find(text)?.groupValues?.get(1)
                ?: error("No project version in pyproject.toml")
        }
        .get()

fun computeVersionCode(version: String): Int {
    val parts = Regex("""^(\d+)\.(\d+)\.(\d+)""").find(version)?.groupValues
        ?: error("Cannot derive Android versionCode from version '$version'")
    return parts[1].toInt() * 10_000 + parts[2].toInt() * 100 + parts[3].toInt()
}

/** Reads a signing or build value from a Gradle property or an environment variable. */
fun configValue(name: String): String? =
    providers.gradleProperty(name).orElse(providers.environmentVariable(name)).orNull
        ?.takeIf { it.isNotEmpty() }

val resolvedVersionCode: Int =
    configValue("YPSO_VERSION_CODE")?.toIntOrNull() ?: computeVersionCode(projectVersion)

/** Copies the files shared with the desktop app into generated assets. */
abstract class SyncSharedContractAssets : DefaultTask() {
    @get:InputFile
    @get:PathSensitive(PathSensitivity.NONE)
    abstract val agent: RegularFileProperty

    @get:InputFile
    @get:PathSensitive(PathSensitivity.NONE)
    abstract val profile: RegularFileProperty

    @get:InputFile
    @get:PathSensitive(PathSensitivity.NONE)
    abstract val errorCodes: RegularFileProperty

    @get:OutputDirectory
    abstract val outputDirectory: DirectoryProperty

    @get:Inject
    abstract val files: FileSystemOperations

    @TaskAction
    fun sync() {
        files.sync {
            from(agent) { rename { "agent.js" } }
            from(profile) {
                into("profiles")
                rename { "mylife-maui-v1.json" }
            }
            from(errorCodes) { rename { "error-codes.json" } }
            into(outputDirectory)
        }
    }
}

/**
 * Fetches (or reads from a local override) and SHA-256-verifies the pinned frida-inject
 * 17.32.1 (android-arm64) `.xz` archive into generated APK assets.
 */
abstract class FetchFridaInjectAsset : DefaultTask() {
    @get:Input
    abstract val fridaVersion: Property<String>

    @get:Input
    abstract val downloadUrl: Property<String>

    @get:Input
    abstract val expectedArchiveSha256: Property<String>

    @get:Input
    @get:Optional
    abstract val localArchiveOverride: Property<String>

    @get:Internal
    abstract val cacheFile: RegularFileProperty

    @get:OutputDirectory
    abstract val outputDirectory: DirectoryProperty

    @TaskAction
    fun fetchAndVerify() {
        val version = fridaVersion.get()
        val archivePin = expectedArchiveSha256.get()
        val outDir = outputDirectory.get().asFile
        outDir.mkdirs()
        val targetName = "frida-inject-$version-android-arm64.xz"
        outDir.listFiles()?.forEach { child ->
            if (child.name != targetName) child.deleteRecursively()
        }
        val targetArchive = outDir.resolve(targetName)

        if (targetArchive.isFile && sha256File(targetArchive) == archivePin) {
            return
        }

        val overridePath = localArchiveOverride.orNull?.takeIf { it.isNotBlank() }
        val sourceArchive = if (overridePath != null) {
            val file = File(overridePath)
            require(file.isFile) { "fridaInjectArchive does not exist: $overridePath" }
            file
        } else {
            val cached = cacheFile.get().asFile
            if (!cached.isFile || sha256File(cached) != archivePin) {
                cached.parentFile?.mkdirs()
                val tmp = cached.resolveSibling("${cached.name}.tmp")
                try {
                    URI.create(downloadUrl.get()).toURL().openConnection().apply {
                        connectTimeout = 30_000
                        readTimeout = 120_000
                        setRequestProperty("User-Agent", "ypso-keys-android-build")
                    }.getInputStream().use { input ->
                        FileOutputStream(tmp).use { output -> input.copyTo(output) }
                    }
                    val actual = sha256File(tmp)
                    if (actual != archivePin) {
                        error("frida-inject archive SHA-256 mismatch: expected $archivePin, got $actual")
                    }
                    if (!tmp.renameTo(cached)) {
                        tmp.copyTo(cached, overwrite = true)
                        tmp.delete()
                    }
                } finally {
                    tmp.delete()
                }
            }
            cached
        }

        val actualArchiveSha = sha256File(sourceArchive)
        if (actualArchiveSha != archivePin) {
            error("frida-inject archive SHA-256 mismatch: expected $archivePin, got $actualArchiveSha")
        }

        val tmpOut = outDir.resolve(".frida-inject-$version.xz.tmp")
        try {
            sourceArchive.copyTo(tmpOut, overwrite = true)
            if (!tmpOut.renameTo(targetArchive)) {
                tmpOut.copyTo(targetArchive, overwrite = true)
                tmpOut.delete()
            }
        } finally {
            tmpOut.delete()
        }
    }

    private fun sha256File(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buf = ByteArray(64 * 1024)
            var read = input.read(buf)
            while (read != -1) {
                digest.update(buf, 0, read)
                read = input.read(buf)
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }
}

val syncSharedContractAssets = tasks.register<SyncSharedContractAssets>("syncSharedContractAssets") {
    description = "Copies the agent, source profile and error codes shared with the desktop app."
    agent = sharedSourceDir.resolve("agent.js")
    profile = sharedDataDir.resolve("mylife-maui-v1.json")
    errorCodes = sharedDataDir.resolve("error-codes.json")
}

val fridaInjectVersion = "17.32.1"
val fetchFridaInjectAsset = tasks.register<FetchFridaInjectAsset>("fetchFridaInjectAsset") {
    description = "Fetches and SHA-256-verifies frida-inject $fridaInjectVersion (arm64) archive."
    fridaVersion = fridaInjectVersion
    downloadUrl = "https://github.com/frida/frida/releases/download/$fridaInjectVersion/frida-inject-$fridaInjectVersion-android-arm64.xz"
    expectedArchiveSha256 = "7c0ce6493fcc3cd76558c405f86cc81e2456f251ac0be644155b023a1e4b5518"
    localArchiveOverride = providers.gradleProperty("fridaInjectArchive")
        .orElse(providers.environmentVariable("YPSO_FRIDA_INJECT_ARCHIVE"))
    cacheFile = rootProject.layout.buildDirectory.file(
        "frida-cache/frida-inject-$fridaInjectVersion-android-arm64.xz",
    )
}

android {
    namespace = "io.github.ypsokeys.android"
    compileSdk = 36

    defaultConfig {
        applicationId = "io.github.ypsokeys.android"
        minSdk = 29
        targetSdk = 35
        versionCode = resolvedVersionCode
        versionName = projectVersion

        ndk { abiFilters += listOf("arm64-v8a") }
    }

    val keystorePath = configValue("YPSO_KEYSTORE_PATH")
    if (keystorePath != null) {
        signingConfigs.create("release") {
            storeFile = rootProject.file(keystorePath)
            storePassword = configValue("YPSO_KEYSTORE_PASSWORD")
            keyAlias = configValue("YPSO_KEY_ALIAS")
            keyPassword = configValue("YPSO_KEY_PASSWORD")
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"))
            // Without a keystore the release APK is built unsigned.
            signingConfig = signingConfigs.findByName("release")
        }
    }

    androidResources {
        // .xz is already compressed; storing it uncompressed avoids wasting CPU in APK packaging.
        noCompress += "xz"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }
}

androidComponents {
    onVariants { variant ->
        variant.sources.assets?.addGeneratedSourceDirectory(
            syncSharedContractAssets,
            SyncSharedContractAssets::outputDirectory,
        )
        variant.sources.assets?.addGeneratedSourceDirectory(
            fetchFridaInjectAsset,
            FetchFridaInjectAsset::outputDirectory,
        )
    }
}

tasks.withType<Test>().configureEach {
    inputs.dir(sharedDataDir).withPropertyName("sharedData")
        .withPathSensitivity(PathSensitivity.RELATIVE)
    inputs.dir(sharedFixturesDir).withPropertyName("sharedFixtures")
        .withPathSensitivity(PathSensitivity.RELATIVE)
    inputs.file(layout.projectDirectory.file("src/main/res/values/strings.xml"))
        .withPropertyName("stringsXml")
        .withPathSensitivity(PathSensitivity.RELATIVE)
    systemProperty("ypso.dataDir", sharedDataDir.absolutePath)
    systemProperty("ypso.fixturesDir", sharedFixturesDir.absolutePath)
}

dependencies {
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.compose.material.icons.extended)
    implementation(libs.androidx.compose.material3)
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.ui.tooling.preview)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.kotlinx.coroutines.android)
    implementation(libs.kotlinx.serialization.json)
    implementation(libs.tukaani.xz)
    debugImplementation(libs.androidx.compose.ui.tooling)

    testImplementation(libs.junit)
    testImplementation(libs.kotlin.test.junit)
    testImplementation(libs.kotlinx.coroutines.test)
}
