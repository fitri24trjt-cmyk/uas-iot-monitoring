
from machine import Pin, ADC, PWM, time_pulse_us
from time import sleep, sleep_us, ticks_ms, ticks_diff, ticks_add
import network
import json
import os
import machine
import urequests
from umqtt.simple import MQTTClient

# ==========================================
# 1. KONFIGURASI WIFI
# ==========================================

WIFI_SSID = "Wokwi-GUEST"
WIFI_PASSWORD = ""

# ==========================================
# 2. KONFIGURASI MQTT EMQX
# ==========================================

MQTT_BROKER = "broker.emqx.io"
MQTT_PORT = 1883

NIM = "2420304010"

MQTT_CLIENT_ID = "ESP32_TRJT_UAS_2420304010"

TOPIC_TELEMETRY = "pcr/trjt/uas/2420304010/telemetry"
TOPIC_BUZZER = "pcr/trjt/uas/2420304010/buzzer"

# ==========================================
# 3. KONFIGURASI OTA GITHUB
# ==========================================

APP_VERSION = "1.0"

GITHUB_USER = "fitri24trjt-cmky"
GITHUB_REPO = "uas-iot-monitoring"
GITHUB_BRANCH = "main"

OTA_BASE_URL = (
    "https://raw.githubusercontent.com/"
    + GITHUB_USER + "/"
    + GITHUB_REPO + "/"
    + GITHUB_BRANCH + "/"
)

# ==========================================
# 4. KONFIGURASI PIN
# ==========================================

# Potensiometer sebagai simulasi soil moisture
soil = ADC(Pin(34))
soil.atten(ADC.ATTN_11DB)

# Sensor ultrasonik HC-SR04
trig = Pin(5, Pin.OUT)
echo = Pin(18, Pin.IN)

# LED hijau
led = Pin(2, Pin.OUT)

# Buzzer
buzzer = PWM(Pin(26))
buzzer.freq(1000)
buzzer.duty_u16(0)

led.value(0)
trig.value(0)

# ==========================================
# 5. VARIABEL SISTEM
# ==========================================

wifi = network.WLAN(network.STA_IF)
mqtt = None

status_buzzer = False

manual_active = False
manual_until = 0

tinggi_tanaman = 0
kelembapan = 0

threshold_on = 65
threshold_off = 75

kategori_tanaman = "SEMAI"
mode = "AUTO"

last_publish = ticks_ms()
last_wifi_attempt = ticks_ms()
last_mqtt_attempt = ticks_ms()
last_status_print = ticks_ms()

led_state = 0
last_led = ticks_ms()

flash_active = False
flash_toggles = 0
flash_led_state = 0
last_flash = ticks_ms()

# ==========================================
# 6. KONEKSI WIFI
# ==========================================

def connect_wifi():

    global last_wifi_attempt
    global last_led, led_state

    last_wifi_attempt = ticks_ms()

    print("Menghubungkan WiFi...")

    wifi.active(True)

    try:
        if not wifi.isconnected():
            wifi.connect(WIFI_SSID, WIFI_PASSWORD)
    except Exception as e:
        print("Info WiFi:", e)

    timeout = 20

    while not wifi.isconnected() and timeout > 0:

        led.value(not led.value())

        sleep(0.2)
        timeout -= 1

    if wifi.isconnected():

        led.value(0)
        led_state = 0
        last_led = ticks_ms()

        print("WiFi berhasil terhubung!")
        print("IP Address:", wifi.ifconfig()[0])

        return True

    print("WiFi belum terhubung.")

    return False

# ==========================================
# 7. FUNGSI OTA GITHUB
# ==========================================

def cek_ota():

    global APP_VERSION

    print("====================================")
    print("PEMERIKSAAN OTA GITHUB")
    print("Versi perangkat:", APP_VERSION)

    try:

        # Mengambil versi dari GitHub
        response = urequests.get(
            OTA_BASE_URL + "version.txt"
        )

        if response.status_code != 200:

            print("Gagal mengambil version.txt")

            response.close()
            return

        versi_baru = response.text.strip()
        response.close()

        print("Versi GitHub:", versi_baru)

        # Jika versi sama
        if versi_baru == APP_VERSION:

            print("Program sudah versi terbaru")
            print("====================================")

            return

        print("Pembaruan ditemukan!")
        print("Mengunduh main.py...")

        # Mengunduh program baru
        response = urequests.get(
            OTA_BASE_URL + "main.py"
        )

        if response.status_code != 200:

            print("Gagal mengunduh main.py")

            response.close()
            return

        kode_baru = response.text
        response.close()

        # Pemeriksaan file
        if len(kode_baru) < 100:

            print("File program tidak valid")
            return

        # Pemeriksaan sintaks
        try:

            compile(
                kode_baru,
                "main.py",
                "exec"
            )

        except Exception as e:

            print("Sintaks program tidak valid:", e)
            return

        # Menyimpan program baru
        with open("main_new.py", "w") as file:

            file.write(kode_baru)

        # Menghapus backup lama
        try:

            os.remove("main_backup.py")

        except OSError:

            pass

        # Mengganti program lama
        try:

            os.rename(
                "main.py",
                "main_backup.py"
            )

            os.rename(
                "main_new.py",
                "main.py"
            )

        except Exception as e:

            print("Gagal mengganti program:", e)

            # Mengembalikan file lama jika gagal
            try:

                os.rename(
                    "main_backup.py",
                    "main.py"
                )

            except:

                pass

            return

        print("====================================")
        print("OTA BERHASIL!")
        print("Versi baru:", versi_baru)
        print("ESP32 akan restart...")
        print("====================================")

        sleep(2)

        machine.reset()

    except Exception as e:

        print("OTA gagal:", e)
        print("Monitoring tetap dilanjutkan")

# ==========================================
# 8. KONTROL BUZZER
# ==========================================

def set_buzzer(status):

    global status_buzzer

    status_buzzer = bool(status)

    if status_buzzer:

        buzzer.freq(1000)
        buzzer.duty_u16(32768)

        print("BUZZER MENYALA")

    else:

        buzzer.duty_u16(0)

        print("BUZZER MATI")

# ==========================================
# 9. MENERIMA PERINTAH MQTT
# ==========================================

def mqtt_callback(topic, msg):

    global manual_active
    global manual_until
    global mode

    perintah = msg.decode().strip().upper()

    print("Perintah MQTT:", perintah)

    if perintah == "ON":

        manual_active = True

        manual_until = ticks_add(
            ticks_ms(), 10000
        )

        mode = "MANUAL"

        set_buzzer(True)

        print("BUZZER MANUAL AKTIF 10 DETIK")

    elif perintah == "OFF":

        manual_active = False
        mode = "AUTO"

        set_buzzer(False)

        print("Kembali ke mode otomatis")

    elif perintah == "AUTO":

        manual_active = False
        mode = "AUTO"

        print("MODE OTOMATIS AKTIF")

    else:

        print("Perintah tidak dikenal")

# ==========================================
# 10. KONEKSI MQTT
# ==========================================

def connect_mqtt():

    global mqtt
    global last_mqtt_attempt

    last_mqtt_attempt = ticks_ms()

    try:

        print("Menghubungkan MQTT EMQX...")

        client = MQTTClient(
            MQTT_CLIENT_ID,
            MQTT_BROKER,
            port=MQTT_PORT,
            keepalive=60
        )

        client.set_callback(mqtt_callback)

        client.connect()

        client.subscribe(TOPIC_BUZZER)

        mqtt = client

        print("MQTT berhasil terhubung!")
        print("Broker:", MQTT_BROKER)
        print("Topic telemetry:", TOPIC_TELEMETRY)
        print("Topic buzzer:", TOPIC_BUZZER)

        return True

    except Exception as e:

        print("MQTT gagal terhubung:", e)

        mqtt = None

        return False

# ==========================================
# 11. MEMBACA KELEMBAPAN TANAH
# ==========================================

def baca_kelembapan():

    nilai_adc = soil.read()

    persen = int(
        (4095 - nilai_adc) * 100 / 4095
    )

    persen = max(0, min(100, persen))

    return persen

# ==========================================
# 12. MEMBACA TINGGI TANAMAN
# ==========================================

def baca_tinggi_tanaman():

    trig.value(0)
    sleep_us(2)

    trig.value(1)
    sleep_us(10)
    trig.value(0)

    try:

        durasi = time_pulse_us(
            echo,
            1,
            30000
        )

        if durasi <= 0:

            return tinggi_tanaman

        jarak = (durasi * 0.0343) / 2

        tinggi = 50 - jarak

        tinggi = max(0, min(50, tinggi))

        return round(tinggi, 1)

    except Exception as e:

        print("Gagal membaca ultrasonik:", e)

        return tinggi_tanaman

# ==========================================
# 13. MENENTUKAN THRESHOLD
# ==========================================

def tentukan_threshold(tinggi):

    global threshold_on
    global threshold_off
    global kategori_tanaman

    if tinggi < 10:

        kategori_tanaman = "SEMAI"

        threshold_on = 65
        threshold_off = 75

    elif tinggi < 20:

        kategori_tanaman = "PERTUMBUHAN"

        threshold_on = 55
        threshold_off = 65

    elif tinggi < 30:

        kategori_tanaman = "REMAJA"

        threshold_on = 45
        threshold_off = 55

    else:

        kategori_tanaman = "DEWASA"

        threshold_on = 40
        threshold_off = 50

# ==========================================
# 14. KONTROL BUZZER OTOMATIS
# ==========================================

def kontrol_buzzer():

    global manual_active
    global mode

    sekarang = ticks_ms()

    if manual_active:

        if ticks_diff(
            manual_until, sekarang
        ) > 0:

            return

        else:

            manual_active = False
            mode = "AUTO"

            set_buzzer(False)

            print("Waktu manual selesai")
            print("Kembali ke mode AUTO")

            return

    if not status_buzzer and kelembapan < threshold_on:

        set_buzzer(True)

    elif status_buzzer and kelembapan >= threshold_off:

        set_buzzer(False)

# ==========================================
# 15. POLA LED INDIKATOR
# ==========================================

def mulai_flash():

    global flash_active
    global flash_toggles
    global flash_led_state
    global last_flash

    flash_active = True

    flash_toggles = 0
    flash_led_state = 0

    last_flash = ticks_ms()

    led.value(0)

def kontrol_led():

    global led_state
    global last_led

    global flash_active
    global flash_toggles
    global flash_led_state
    global last_flash

    sekarang = ticks_ms()

    if manual_active and status_buzzer:

        led.value(1)

        return

    if not wifi.isconnected():

        flash_active = False

        if ticks_diff(sekarang, last_led) >= 200:

            last_led = sekarang

            led_state = 1 - led_state

            led.value(led_state)

        return

    if flash_active:

        if ticks_diff(sekarang, last_flash) >= 250:

            last_flash = sekarang

            flash_led_state = 1 - flash_led_state

            led.value(flash_led_state)

            flash_toggles += 1

            if flash_toggles >= 8:

                flash_active = False

                led.value(0)

                led_state = 0
                last_led = ticks_ms()

        return

    if ticks_diff(sekarang, last_led) >= 1000:

        last_led = sekarang

        led_state = 1 - led_state

        led.value(led_state)

# ==========================================
# 16. MENGIRIM DATA TELEMETRI MQTT
# ==========================================

def kirim_telemetri():

    global mqtt

    if mqtt is None:
        return

    data = {

        "nim": NIM,

        "tinggi_tanaman": tinggi_tanaman,

        "kelembapan": kelembapan,

        "status_buzzer": (
            "ON" if status_buzzer else "OFF"
        ),

        "threshold_aktif": {

            "on": threshold_on,

            "off": threshold_off
        },

        "threshold_on": threshold_on,

        "threshold_off": threshold_off,

        "kategori_tanaman": kategori_tanaman,

        "mode": mode
    }

    try:

        payload = json.dumps(data)

        mqtt.publish(
            TOPIC_TELEMETRY,
            payload.encode()
        )

        print("Data berhasil dikirim ke MQTT:")
        print(payload)

        mulai_flash()

    except Exception as e:

        print("Gagal mengirim MQTT:", e)

        try:
            mqtt.disconnect()
        except:
            pass

        mqtt = None

# ==========================================
# 17. PROGRAM UTAMA
# ==========================================

print("====================================")
print(" SISTEM MONITORING TANAMAN IoT")
print(" AKTUATOR: BUZZER")
print(" VERSI PROGRAM:", APP_VERSION)
print("====================================")

print("NIM:", NIM)
print("Broker:", MQTT_BROKER)

# Koneksi awal WiFi
connect_wifi()

# Pemeriksaan OTA setelah WiFi terhubung
if wifi.isconnected():

    cek_ota()

# Koneksi awal MQTT
if wifi.isconnected():

    connect_mqtt()

# Atur timer awal
last_publish = ticks_ms()
last_status_print = ticks_ms()

# ==========================================
# 18. LOOP UTAMA
# ==========================================

while True:

    try:

        sekarang = ticks_ms()

        # ----------------------------------
        # A. PERIKSA KONEKSI WIFI
        # ----------------------------------

        if not wifi.isconnected():

            if mqtt is not None:

                try:
                    mqtt.disconnect()
                except:
                    pass

                mqtt = None

            if ticks_diff(
                sekarang,
                last_wifi_attempt
            ) >= 5000:

                connect_wifi()

        # ----------------------------------
        # B. PERIKSA KONEKSI MQTT
        # ----------------------------------

        if wifi.isconnected():

            if mqtt is None:

                if ticks_diff(
                    sekarang,
                    last_mqtt_attempt
                ) >= 5000:

                    connect_mqtt()

            else:

                try:

                    mqtt.check_msg()

                except Exception as e:

                    print("MQTT terputus:", e)

                    try:
                        mqtt.disconnect()
                    except:
                        pass

                    mqtt = None

        # ----------------------------------
        # C. MEMBACA SENSOR
        # ----------------------------------

        kelembapan = baca_kelembapan()

        tinggi_tanaman = baca_tinggi_tanaman()

        # ----------------------------------
        # D. MENENTUKAN THRESHOLD
        # ----------------------------------

        tentukan_threshold(tinggi_tanaman)

        # ----------------------------------
        # E. KONTROL BUZZER
        # ----------------------------------

        kontrol_buzzer()

        # ----------------------------------
        # F. KONTROL LED
        # ----------------------------------

        kontrol_led()

        # ----------------------------------
        # G. KIRIM DATA SETIAP 3 DETIK
        # ----------------------------------

        sekarang = ticks_ms()

        if ticks_diff(
            sekarang,
            last_publish
        ) >= 3000:

            last_publish = sekarang

            kirim_telemetri()

        # ----------------------------------
        # H. MENAMPILKAN DATA SERIAL
        # ----------------------------------

        if ticks_diff(
            sekarang,
            last_status_print
        ) >= 2000:

            last_status_print = sekarang

            print("--------------------------------")

            print(
                "Tinggi tanaman :",
                tinggi_tanaman,
                "cm"
            )

            print(
                "Kelembapan     :",
                kelembapan,
                "%"
            )

            print(
                "Kategori       :",
                kategori_tanaman
            )

            print(
                "Threshold ON   :",
                threshold_on,
                "%"
            )

            print(
                "Threshold OFF  :",
                threshold_off,
                "%"
            )

            print(
                "Status buzzer  :",
                "ON" if status_buzzer else "OFF"
            )

            print(
                "Mode           :",
                mode
            )

        sleep(0.02)

    except Exception as e:

        print("Kesalahan sistem:", e)

        sleep(1)
