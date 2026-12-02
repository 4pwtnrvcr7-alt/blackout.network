// BLACKOUT.NETWORK Comms firmware 1.0.0
// Newline-delimited JSON over USB serial (115200) + BN1 LoRa frames at 915.0 MHz.
#include <Arduino.h>
#include <SPI.h>
#include <Preferences.h>
#include <RadioLib.h>

#ifndef BN_FW_VERSION
#define BN_FW_VERSION "1.0.0"
#endif

static const float BN_FREQ = 915.0;
static const float BN_BW = 125.0;
static const uint8_t BN_SF = 9;
static const uint8_t BN_CR = 7;
static const uint8_t BN_SYNC = 0x34;
static const int8_t BN_PWR = 20;
static const uint16_t BN_PREAMBLE = 8;

#if defined(BN_BOARD_XIAO_S3)
  static const char* BOARD_ID = "xiao_esp32s3";
  #define P_SCK 7
  #define P_MISO 8
  #define P_MOSI 9
  #define P_CS 41
  #define P_DIO1 39
  #define P_RST 42
  #define P_BUSY 40
  #define P_RFSW 38
  SX1262 sx = new Module(P_CS, P_DIO1, P_RST, P_BUSY);
#elif defined(BN_BOARD_HELTEC_V3)
  static const char* BOARD_ID = "heltec_v3";
  #define P_SCK 9
  #define P_MISO 11
  #define P_MOSI 10
  #define P_CS 8
  #define P_DIO1 14
  #define P_RST 12
  #define P_BUSY 13
  SX1262 sx = new Module(P_CS, P_DIO1, P_RST, P_BUSY);
#else
  static const char* BOARD_ID = "esp32_generic";
  // Common ESP32 LoRa board wiring (SCK 5, MISO 19, MOSI 27, CS 18, RST 23).
  #define P_SCK 5
  #define P_MISO 19
  #define P_MOSI 27
  #define P_CS 18
  #define P_RST 23
  #define P_DIO0 26
  #define P_DIO1_62 33
  #define P_BUSY_62 32
  SX1276 sx76 = new Module(P_CS, P_DIO0, P_RST, RADIOLIB_NC);
  SX1262 sx = new Module(P_CS, P_DIO1_62, P_RST, P_BUSY_62);
#endif

Preferences prefs;
PhysicalLayer* radio = nullptr;
bool radioOk = false;
volatile bool rxFlag = false;
String nodeId, devName, lineBuf;
uint32_t msgCounter = 0;

void IRAM_ATTR onRadioIrq() { rxFlag = true; }

String jsonEscape(const String& s) {
  String o; o.reserve(s.length() + 8);
  for (size_t i = 0; i < s.length(); i++) {
    char c = s[i];
    switch (c) {
      case '"': o += "\\\""; break;
      case '\\': o += "\\\\"; break;
      case '\n': o += "\\n"; break;
      case '\r': o += "\\r"; break;
      case '\t': o += "\\t"; break;
      default:
        if ((uint8_t)c < 0x20) { char b[8]; snprintf(b, sizeof b, "\\u%04x", c); o += b; }
        else o += c;
    }
  }
  return o;
}

// Minimal JSON string field reader for flat command objects.
bool jsonGet(const String& j, const char* key, String& out) {
  String k = String("\"") + key + "\"";
  int i = j.indexOf(k);
  if (i < 0) return false;
  i = j.indexOf(':', i + k.length());
  if (i < 0) return false;
  i++;
  while (i < (int)j.length() && (j[i] == ' ' || j[i] == '\t')) i++;
  if (i >= (int)j.length() || j[i] != '"') return false;
  i++;
  out = "";
  while (i < (int)j.length()) {
    char c = j[i++];
    if (c == '"') return true;
    if (c == '\\' && i < (int)j.length()) {
      char e = j[i++];
      if (e == 'n') out += '\n'; else if (e == 't') out += '\t'; else if (e == 'r') out += '\r';
      else if (e == 'u' && i + 4 <= (int)j.length()) {
        long cp = strtol(j.substring(i, i + 4).c_str(), nullptr, 16); i += 4;
        if (cp < 0x80) out += (char)cp;
        else if (cp < 0x800) { out += (char)(0xC0 | (cp >> 6)); out += (char)(0x80 | (cp & 0x3F)); }
        else { out += (char)(0xE0 | (cp >> 12)); out += (char)(0x80 | ((cp >> 6) & 0x3F)); out += (char)(0x80 | (cp & 0x3F)); }
      } else out += e;
    } else out += c;
  }
  return false;
}

String clean(const String& s, size_t maxLen) {
  String o;
  for (size_t i = 0; i < s.length() && o.length() < maxLen; i++) {
    char c = s[i];
    if (c == '|' || c == '\n' || c == '\r') c = ' ';
    o += c;
  }
  o.trim();
  return o;
}

void emitReady() {
  Serial.print("{\"evt\":\"ready\",\"brand\":\"BLACKOUT.NETWORK\",\"fw\":\"" BN_FW_VERSION "\",\"board\":\"");
  Serial.print(BOARD_ID);
  Serial.print("\",\"node_id\":\""); Serial.print(nodeId);
  Serial.print("\",\"name\":\""); Serial.print(jsonEscape(devName));
  Serial.print("\",\"radio\":\""); Serial.print(radioOk ? "ok" : "no_radio");
  Serial.println("\",\"freq\":915.0}");
}

void emitError(const char* msg) {
  Serial.print("{\"evt\":\"error\",\"msg\":\""); Serial.print(msg); Serial.println("\"}");
}

template <typename T>
bool configure(T& r) {
  if (r.setSyncWord(BN_SYNC) != RADIOLIB_ERR_NONE) return false;
  if (r.setOutputPower(BN_PWR) != RADIOLIB_ERR_NONE) return false;
  if (r.setCRC(true) != RADIOLIB_ERR_NONE) return false;
  return true;
}

void startRadio() {
  SPI.begin(P_SCK, P_MISO, P_MOSI, P_CS);
#if defined(BN_BOARD_XIAO_S3) || defined(BN_BOARD_HELTEC_V3)
  int st = sx.begin(BN_FREQ, BN_BW, BN_SF, BN_CR, BN_SYNC, BN_PWR, BN_PREAMBLE, 1.8, false);
  if (st != RADIOLIB_ERR_NONE) st = sx.begin(BN_FREQ, BN_BW, BN_SF, BN_CR, BN_SYNC, BN_PWR, BN_PREAMBLE, 0.0, false);
  if (st == RADIOLIB_ERR_NONE) {
    sx.setDio2AsRfSwitch(true);
  #if defined(P_RFSW)
    sx.setRfSwitchPins(P_RFSW, RADIOLIB_NC);
  #endif
    sx.setCurrentLimit(140);
    if (configure(sx)) { sx.setDio1Action(onRadioIrq); radio = &sx; radioOk = true; }
  }
#else
  int st = sx76.begin(BN_FREQ, BN_BW, BN_SF, BN_CR, BN_SYNC, 17, BN_PREAMBLE, 0);
  if (st == RADIOLIB_ERR_NONE) {
    sx76.setSyncWord(BN_SYNC); sx76.setCRC(true);
    sx76.setDio0Action(onRadioIrq, RISING); radio = &sx76; radioOk = true;
  } else {
    st = sx.begin(BN_FREQ, BN_BW, BN_SF, BN_CR, BN_SYNC, BN_PWR, BN_PREAMBLE, 1.8, false);
    if (st != RADIOLIB_ERR_NONE) st = sx.begin(BN_FREQ, BN_BW, BN_SF, BN_CR, BN_SYNC, BN_PWR, BN_PREAMBLE, 0.0, false);
    if (st == RADIOLIB_ERR_NONE) {
      sx.setDio2AsRfSwitch(true);
      if (configure(sx)) { sx.setDio1Action(onRadioIrq); radio = &sx; radioOk = true; }
    }
  }
#endif
  if (radioOk) radio->startReceive();
}

void handleSend(const String& line) {
  String text, to;
  if (!jsonGet(line, "text", text)) { emitError("missing text"); return; }
  if (!jsonGet(line, "to", to)) to = "broadcast";
  text = clean(text, 180);
  if (!text.length()) { emitError("empty text"); return; }
  uint32_t id = ++msgCounter;
  bool tx = false;
  if (radioOk) {
    String frame = "BN1|" + nodeId + "|" + clean(devName, 24) + "|" + text;
    int st = radio->transmit(frame);
    tx = (st == RADIOLIB_ERR_NONE);
    rxFlag = false;
    radio->startReceive();
  }
  Serial.print("{\"evt\":\"sent\",\"id\":"); Serial.print(id);
  Serial.print(",\"to\":\""); Serial.print(jsonEscape(to));
  Serial.print("\",\"text\":\""); Serial.print(jsonEscape(text));
  Serial.print("\",\"radio_tx\":"); Serial.print(tx ? "true" : "false");
  Serial.println("}");
}

void handleLine(String line) {
  line.trim();
  if (!line.length() || line[0] != '{') return;
  String cmd;
  if (!jsonGet(line, "cmd", cmd)) { emitError("missing cmd"); return; }
  if (cmd == "ping") { emitReady(); return; }
  if (cmd == "set_name") {
    String n;
    if (!jsonGet(line, "name", n)) { emitError("missing name"); return; }
    n = clean(n, 24);
    if (!n.length()) { emitError("empty name"); return; }
    devName = n; prefs.putString("name", devName);
    Serial.print("{\"evt\":\"name_set\",\"name\":\""); Serial.print(jsonEscape(devName)); Serial.println("\"}");
    return;
  }
  if (cmd == "send") { handleSend(line); return; }
  emitError("unknown cmd");
}

void handleRx() {
  rxFlag = false;
  if (!radioOk) return;
  String data;
  int st = radio->readData(data);
  if (st == RADIOLIB_ERR_NONE && data.startsWith("BN1|")) {
    int a = data.indexOf('|', 4);
    int b = a < 0 ? -1 : data.indexOf('|', a + 1);
    if (a > 4 && b > a) {
      String from = data.substring(4, a), name = data.substring(a + 1, b), text = data.substring(b + 1);
      if (from != nodeId) {
        Serial.print("{\"evt\":\"rx\",\"from\":\""); Serial.print(jsonEscape(from));
        Serial.print("\",\"name\":\""); Serial.print(jsonEscape(name));
        Serial.print("\",\"text\":\""); Serial.print(jsonEscape(text));
        Serial.print("\",\"rssi\":"); Serial.print((int)radio->getRSSI());
        Serial.print(",\"snr\":"); Serial.print(radio->getSNR(), 1);
        Serial.println("}");
      }
    }
  }
  radio->startReceive();
}

void setup() {
  Serial.begin(115200);
  uint32_t t0 = millis();
  while (!Serial && millis() - t0 < 1500) delay(10);
  uint64_t mac = ESP.getEfuseMac();
  char id[9];
  snprintf(id, sizeof id, "%02x%02x%02x%02x", (uint8_t)(mac >> 16), (uint8_t)(mac >> 24), (uint8_t)(mac >> 32), (uint8_t)(mac >> 40));
  nodeId = id;
  prefs.begin("bncomms", false);
  devName = prefs.getString("name", "BN-" + nodeId.substring(4));
  startRadio();
  emitReady();
}

void loop() {
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\n') { handleLine(lineBuf); lineBuf = ""; }
    else if (c != '\r' && lineBuf.length() < 600) lineBuf += c;
  }
  if (rxFlag) handleRx();
  delay(2);
}
