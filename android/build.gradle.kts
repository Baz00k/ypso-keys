plugins {
    // AGP 9 compiles Kotlin itself, so org.jetbrains.kotlin.android must not be applied.
    alias(libs.plugins.android.application) apply false
    alias(libs.plugins.kotlin.compose) apply false
    alias(libs.plugins.kotlin.serialization) apply false
}
