[app]
title = NoteComplete Companion
package.name = notecompletecompanion
package.domain = org.notecomplete

source.dir = .
source.include_exts = py,png,jpg,kv,atlas,sh,svg,json
source.exclude_dirs = tests,bin,.git,.github,.buildozer,docs

version = 0.1.2

requirements = python3==3.11.5,hostpython3==3.11.5,kivy==2.3.0,kivymd==2.0.0,materialyoucolor==3.1.0,materialshapes,asyncgui,asynckivy,pillow,pygments,pyjnius,requests,urllib3,certifi

icon.filename = %(source.dir)s/assets/icon.png
presplash.filename = %(source.dir)s/assets/presplash.png
presplash.color = #087bff

orientation = portrait
fullscreen = 0

# Sticky Android Foreground Service so the backend stays alive when the GUI is closed
services = companion:service/main.py:sticky

# Android permissions (HTTP bridge, Foreground Service, Bluetooth discovery)
android.permissions = INTERNET,ACCESS_NETWORK_STATE,ACCESS_WIFI_STATE,FOREGROUND_SERVICE,FOREGROUND_SERVICE_DATA_SYNC,WAKE_LOCK,POST_NOTIFICATIONS,BLUETOOTH,BLUETOOTH_ADMIN,BLUETOOTH_SCAN,BLUETOOTH_CONNECT,BLUETOOTH_ADVERTISE,ACCESS_FINE_LOCATION

android.api = 34
android.minapi = 26
android.ndk = 25b
android.archs = arm64-v8a
android.accept_sdk_license = True
android.allow_backup = True

[buildozer]
log_level = 2
warn_on_root = 0
