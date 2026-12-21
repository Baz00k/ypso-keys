# Research sources

Main reference for the pump protocol and app storage: [SandraK82/ypsopump-research](https://github.com/SandraK82/ypsopump-research), reviewed at commit `de7e867241fafd2fb8061ceeecf42af2883b9eb4`.

## Extraction

- [Frida key extraction](https://github.com/SandraK82/ypsopump-research/blob/de7e867241fafd2fb8061ceeecf42af2883b9eb4/guides/frida-key-extraction.md)
- [Key exchange](https://github.com/SandraK82/ypsopump-research/blob/de7e867241fafd2fb8061ceeecf42af2883b9eb4/docs/04-key-exchange.md)
- [Key lifecycle](https://github.com/SandraK82/ypsopump-research/blob/de7e867241fafd2fb8061ceeecf42af2883b9eb4/docs/19-key-lifecycle-pump-rotation.md)
- [MAUI SecureStorage Android source](https://github.com/dotnet/maui/blob/main/src/Essentials/src/SecureStorage/SecureStorage.android.cs)
- [Frida JavaScript API](https://frida.re/docs/javascript-api/)
- [Frida Android examples](https://frida.re/docs/examples/android/)

## AAPS handoff

Current target, [`Baz00k/AndroidAPS-plus`](https://github.com/Baz00k/AndroidAPS-plus):

- [YpsoKeyImport.kt](https://github.com/Baz00k/AndroidAPS-plus/blob/main/pump/ypsopump/src/main/kotlin/app/aaps/pump/ypsopump/driver/YpsoKeyImport.kt) — parses the session file or a bare hex key
- [YpsoIdentity.kt](https://github.com/Baz00k/AndroidAPS-plus/blob/main/pump/ypsopump/src/main/kotlin/app/aaps/pump/ypsopump/driver/YpsoIdentity.kt) — the serial↔address rule this tool mirrors in `model.aaps_identity_ok`
- [YpsoPairWizardScreen.kt](https://github.com/Baz00k/AndroidAPS-plus/blob/main/pump/ypsopump/src/main/kotlin/app/aaps/pump/ypsopump/compose/YpsoPairWizardScreen.kt) — the import UI

Previous driver, [`Baz00k/AndroidAPS`](https://github.com/Baz00k/AndroidAPS), still reads the same file:

- [YpsoSessionDocument.kt](https://github.com/Baz00k/AndroidAPS/blob/main/pump/ypsopump/src/main/kotlin/app/aaps/pump/ypsopump/provisioning/YpsoSessionDocument.kt)
- [YpsoPump connection setup](https://github.com/Baz00k/AndroidAPS/blob/main/pump/ypsopump/docs/provisioning.md)

This repository includes no code from unlicensed third-party YpsoPump tools.
