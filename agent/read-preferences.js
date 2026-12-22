import Java from 'frida-java-bridge';

// Install before resuming a Frida-spawned process. Park its main thread BEFORE
// Application.attach executes; application initialization, activities and services
// cannot run. The host kills this process after reading; the latch is never released.
let donorContext = null;
Java.performNow(() => {
  const ContextImpl = Java.use('android.app.ContextImpl');
  const origGetAppCtx = ContextImpl.getApplicationContext.overload();
  origGetAppCtx.implementation = function () {
    if (donorContext !== null) {
      return this;
    }
    return origGetAppCtx.call(this);
  };
  Java.use('android.app.Application').attach.overload('android.content.Context')
    .implementation = function (context) {
      donorContext = Java.retain(context);
      Java.classFactory.loader = context.getClassLoader();
      Java.use('java.util.concurrent.CountDownLatch').$new(1).await();
    };
});

function resolveEnumConstant(enumClass, name) {
  try {
    return enumClass.valueOf(name);
  } catch (_) {
    return enumClass[name].value;
  }
}

function createEncryptedPrefs(Prefs, config, context) {
  const StringCls = Java.use('java.lang.String').class;
  const ContextCls = Java.use('android.content.Context').class;
  const SharedPrefsCls = Java.use('android.content.SharedPreferences').class;
  const Modifier = Java.use('java.lang.reflect.Modifier');
  let expectedKeyCls = null;
  let expectedValCls = null;
  try {
    expectedKeyCls = Java.use(
      'androidx.security.crypto.EncryptedSharedPreferences$PrefKeyEncryptionScheme'
    ).class;
    expectedValCls = Java.use(
      'androidx.security.crypto.EncryptedSharedPreferences$PrefValueEncryptionScheme'
    ).class;
  } catch (_) {
    // R8 may rename the inner scheme enums; fall back to matching enum parameters below.
    expectedKeyCls = null;
    expectedValCls = null;
  }
  const methods = Prefs.class.getDeclaredMethods();
  let factory = null;
  let keyTypeName = null;
  let valTypeName = null;
  for (let i = 0; i < methods.length; i++) {
    const m = methods[i];
    if (!Modifier.isStatic(m.getModifiers())) continue;
    if (!SharedPrefsCls.isAssignableFrom(m.getReturnType())) continue;
    const params = m.getParameterTypes();
    if (
      params.length === 5 &&
      params[0].equals(StringCls) &&
      params[1].equals(StringCls) &&
      params[2].equals(ContextCls) &&
      (expectedKeyCls !== null
        ? params[3].equals(expectedKeyCls) && params[4].equals(expectedValCls)
        : params[3].isEnum() && params[4].isEnum())
    ) {
      if (factory !== null) {
        throw new Error('AMBIGUOUS_FACTORY');
      }
      factory = m;
      keyTypeName = String(params[3].getName());
      valTypeName = String(params[4].getName());
    }
  }
  if (factory === null) {
    throw new Error('FACTORY_MISSING');
  }
  const keys = Java.use(keyTypeName);
  const values = Java.use(valTypeName);
  factory.setAccessible(true);
  const args = Java.array('java.lang.Object', [
    config.preferences,
    config.alias,
    context,
    resolveEnumConstant(keys, 'AES256_SIV'),
    resolveEnumConstant(values, 'AES256_GCM'),
  ]);
  return Java.cast(factory.invoke(null, args), Java.use('android.content.SharedPreferences'));
}

function readScalar(prefs, key) {
  if (!prefs.contains(key)) {
    return null;
  }
  try {
    const value = prefs.getString(key, null);
    return value === null ? null : String(value);
  } catch (_) {
    try {
      return String(prefs.getLong(key, -1));
    } catch (_) {
      return String(prefs.getInt(key, -1));
    }
  }
}

// The host imposes a deadline and always force-stops the app after this RPC.
rpc.exports.read = (config) => new Promise((resolve, reject) => {
  Java.performNow(() => {
    let stage = 'context';
    try {
      const context = donorContext;
      if (context === null) { reject(new Error('CONTEXT_NOT_READY')); return; }
      stage = 'bluetooth';
      const adapter = Java.use('android.bluetooth.BluetoothAdapter').getDefaultAdapter();
      if (adapter !== null && adapter.getState() !== 10) {
        reject(new Error('BLUETOOTH_NOT_OFF')); return;
      }
      stage = 'file';
      const file = Java.use('java.io.File').$new(
        context.getApplicationInfo().dataDir.value + '/' + config.preferences_path);
      if (!file.isFile()) { reject(new Error('PREFERENCES_MISSING')); return; }
      const plain = context.getSharedPreferences(config.preferences, 0);
      for (const name of ['__androidx_security_crypto_encrypted_prefs_key_keyset__',
                          '__androidx_security_crypto_encrypted_prefs_value_keyset__']) {
        if (!plain.contains(name)) { reject(new Error('KEYSET_MISSING')); return; }
      }
      stage = 'keystore';
      const store = Java.use('java.security.KeyStore').getInstance('AndroidKeyStore');
      store.load(null);
      if (!store.containsAlias(config.alias)) { reject(new Error('MASTER_KEY_MISSING')); return; }
      stage = 'classes';
      const Prefs = Java.use('androidx.security.crypto.EncryptedSharedPreferences');
      stage = 'create';
      const prefs = createEncryptedPrefs(Prefs, config, context);
      stage = 'read';
      const result = {};
      if (config.identity === 'camaps-pstore-v1') {
        // CamAPS FX stores bare key names; read only the configured fields (never getAll).
        if (!prefs.contains(config.fields.shared_key)) {
          reject(new Error('AMBIGUOUS_KEY_RECORD')); return;
        }
        for (const [field, name] of Object.entries(config.fields)) {
          result[field] = readScalar(prefs, name);
        }
      } else {
        // Decrypt preference NAMES only. Never enumerate credential/private-key values.
        const encryptedNames = plain.getAll().keySet().iterator();
        const prefixes = [];
        while (encryptedNames.hasNext()) {
          const encrypted = String(encryptedNames.next());
          if (encrypted.startsWith('__androidx_security_crypto_')) continue;
          const name = String(Java.cast(prefs, Prefs).decryptKey(encrypted));
          if (name.endsWith(config.fields.shared_key)) {
            prefixes.push(name.slice(0, -config.fields.shared_key.length));
          }
        }
        if (prefixes.length !== 1) { reject(new Error('AMBIGUOUS_KEY_RECORD')); return; }
        for (const [field, name] of Object.entries(config.fields)) {
          result[field] = readScalar(prefs, prefixes[0] + name);
        }
      }
      const info = context.getPackageManager().getPackageInfo(config.package, 0);
      result.app_version = String(info.versionName.value);
      if (config.identity === 'mylife-db-v1') {
        stage = 'identity';
        const db = Java.use('android.database.sqlite.SQLiteDatabase').openDatabase(
          context.getApplicationInfo().dataDir.value + '/' + config.identity_config.database_path, null, 1);
        try {
          const cursor = db.rawQuery(config.identity_config.query, null);
          try {
            if (cursor.getCount() !== 1) { reject(new Error('AMBIGUOUS_PUMP_RECORD')); return; }
            cursor.moveToFirst();
            result.pump_serial = String(cursor.getString(0));
            result.pump_uuid = String(cursor.getString(1));
          } finally { cursor.close(); }
        } finally { db.close(); }
      }
      resolve(result);
    } catch (_) {
      reject(new Error('PREFERENCE_READ_FAILED_' + stage));
    }
  });
});
