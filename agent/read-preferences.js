import Java from 'frida-java-bridge';

// Install before resuming a Frida-spawned process. Park its main thread BEFORE
// Application.attach executes; application initialization, activities and services
// cannot run. The host kills this process after reading; the latch is never released.
let donorContext = null;
let autoConfig = null;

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

function readPreferencesSync(config) {
  let stage = 'context';
  try {
    const context = donorContext;
    if (context === null) { throw new Error('CONTEXT_NOT_READY'); }
    stage = 'bluetooth';
    const adapter = Java.use('android.bluetooth.BluetoothAdapter').getDefaultAdapter();
    if (adapter !== null && adapter.getState() !== 10) {
      throw new Error('BLUETOOTH_NOT_OFF');
    }
    stage = 'file';
    const file = Java.use('java.io.File').$new(
      context.getApplicationInfo().dataDir.value + '/' + config.preferences_path);
    if (!file.isFile()) { throw new Error('PREFERENCES_MISSING'); }
    const plain = context.getSharedPreferences(config.preferences, 0);
    for (const name of ['__androidx_security_crypto_encrypted_prefs_key_keyset__',
                        '__androidx_security_crypto_encrypted_prefs_value_keyset__']) {
      if (!plain.contains(name)) { throw new Error('KEYSET_MISSING'); }
    }
    stage = 'keystore';
    const store = Java.use('java.security.KeyStore').getInstance('AndroidKeyStore');
    store.load(null);
    if (!store.containsAlias(config.alias)) { throw new Error('MASTER_KEY_MISSING'); }
    stage = 'classes';
    const Prefs = Java.use('androidx.security.crypto.EncryptedSharedPreferences');
    stage = 'create';
    const prefs = createEncryptedPrefs(Prefs, config, context);
    stage = 'read';
    const result = {};
    if (config.identity === 'camaps-pstore-v1') {
      // CamAPS FX stores bare key names; read only the configured fields (never getAll).
      if (!prefs.contains(config.fields.shared_key)) {
        throw new Error('AMBIGUOUS_KEY_RECORD');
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
      if (prefixes.length !== 1) { throw new Error('AMBIGUOUS_KEY_RECORD'); }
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
          if (cursor.getCount() !== 1) { throw new Error('AMBIGUOUS_PUMP_RECORD'); }
          cursor.moveToFirst();
          result.pump_serial = String(cursor.getString(0));
          result.pump_uuid = String(cursor.getString(1));
        } finally { cursor.close(); }
      } finally { db.close(); }
    }
    return result;
  } catch (error) {
    const known = new Set([
      'CONTEXT_NOT_READY', 'BLUETOOTH_NOT_OFF', 'PREFERENCES_MISSING',
      'KEYSET_MISSING', 'MASTER_KEY_MISSING', 'AMBIGUOUS_KEY_RECORD',
      'AMBIGUOUS_PUMP_RECORD',
    ]);
    if (error && typeof error.message === 'string' && known.has(error.message)) {
      throw error;
    }
    throw new Error('PREFERENCE_READ_FAILED_' + stage);
  }
}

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
      if (autoConfig !== null) {
        try {
          const data = readPreferencesSync(autoConfig);
          send({ ypso_keys: 1, ok: true, data });
        } catch (error) {
          const code = error && typeof error.message === 'string'
            ? error.message
            : 'PREFERENCE_READ_FAILED';
          send({ ypso_keys: 1, ok: false, code });
        }
        // Flush frida-inject's stdout stream before parking on the latch.
        console.log('YPSO_KEYS_DONE');
      }
      Java.use('java.util.concurrent.CountDownLatch').$new(1).await();
    };
});

// Used by frida-inject (--parameters JSON) for self-service on-device extraction.
// Desktop worker.py never calls init and invokes rpc.exports.read(config) directly.
rpc.exports.init = (_stage, parameters) => {
  if (parameters && typeof parameters === 'object'
      && parameters.ypso_keys_auto === true && parameters.config) {
    autoConfig = parameters.config;
  }
};

// The host imposes a deadline and always force-stops the app after this RPC.
rpc.exports.read = (config) => new Promise((resolve, reject) => {
  Java.performNow(() => {
    try {
      resolve(readPreferencesSync(config));
    } catch (error) {
      reject(error);
    }
  });
});
