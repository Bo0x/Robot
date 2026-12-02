#pragma once
// Small JSON reader for the robot's API. Plain C++ (no Arduino dependencies) so
// it can be unit-tested on a PC: see firmware/tests/.
//
// Supports objects, arrays, strings (with escapes), numbers, true/false/null.
// Nesting depth and input size are limited to protect the robot's memory.

#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <string>
#include <vector>

struct JsonValue {
  enum Type : uint8_t { NUL, BOOL, NUM, STR, ARR, OBJ };
  Type type = NUL;
  bool b = false;
  double n = 0;
  std::string s;
  std::vector<JsonValue> items;   // array elements, or object values
  std::vector<std::string> keys;  // object keys (same order as items)

  bool isBool() const { return type == BOOL; }
  bool isNum() const { return type == NUM; }
  bool isStr() const { return type == STR; }
  bool isObj() const { return type == OBJ; }
  bool isArr() const { return type == ARR; }

  const JsonValue* get(const char* key) const {
    if (type != OBJ) return nullptr;
    for (size_t i = 0; i < keys.size(); i++) {
      if (keys[i] == key) return &items[i];
    }
    return nullptr;
  }
};

static const size_t JSON_MAX_INPUT = 16384;
static const int JSON_MAX_DEPTH = 10;

class JsonParser {
 public:
  JsonParser(const char* text, size_t len) : p_(text), end_(text + len) {}

  bool parse(JsonValue& out, std::string* err) {
    if ((size_t)(end_ - p_) > JSON_MAX_INPUT) return fail(err, "body too large");
    skipWs();
    if (!value(out, 0)) return fail(err, error_);
    skipWs();
    if (p_ != end_) return fail(err, "unexpected data after JSON");
    return true;
  }

 private:
  const char* p_;
  const char* end_;
  const char* error_ = "invalid JSON";

  static bool fail(std::string* err, const char* msg) {
    if (err) *err = msg;
    return false;
  }
  bool bad(const char* msg) {
    error_ = msg;
    return false;
  }

  void skipWs() {
    while (p_ < end_ && (*p_ == ' ' || *p_ == '\t' || *p_ == '\n' || *p_ == '\r')) p_++;
  }

  bool literal(const char* word) {
    size_t n = strlen(word);
    if ((size_t)(end_ - p_) < n || strncmp(p_, word, n) != 0) return bad("invalid JSON value");
    p_ += n;
    return true;
  }

  bool value(JsonValue& v, int depth) {
    if (depth > JSON_MAX_DEPTH) return bad("JSON nested too deeply");
    if (p_ >= end_) return bad("unexpected end of JSON");
    char c = *p_;
    if (c == '{') return object(v, depth);
    if (c == '[') return array(v, depth);
    if (c == '"') {
      v.type = JsonValue::STR;
      return string(v.s);
    }
    if (c == 't') { v.type = JsonValue::BOOL; v.b = true; return literal("true"); }
    if (c == 'f') { v.type = JsonValue::BOOL; v.b = false; return literal("false"); }
    if (c == 'n') { v.type = JsonValue::NUL; return literal("null"); }
    if (c == '-' || (c >= '0' && c <= '9')) return number(v);
    return bad("invalid JSON value");
  }

  bool number(JsonValue& v) {
    const char* start = p_;
    if (p_ < end_ && *p_ == '-') p_++;
    while (p_ < end_ && ((*p_ >= '0' && *p_ <= '9') || *p_ == '.' || *p_ == 'e' ||
                         *p_ == 'E' || *p_ == '+' || *p_ == '-')) {
      p_++;
    }
    size_t len = p_ - start;
    if (len == 0 || len > 32) return bad("invalid number");
    char buf[33];
    memcpy(buf, start, len);
    buf[len] = '\0';
    char* stop = nullptr;
    v.type = JsonValue::NUM;
    v.n = strtod(buf, &stop);
    if (stop != buf + len) return bad("invalid number");
    return true;
  }

  static void appendUtf8(std::string& out, uint32_t cp) {
    if (cp < 0x80) {
      out += (char)cp;
    } else if (cp < 0x800) {
      out += (char)(0xC0 | (cp >> 6));
      out += (char)(0x80 | (cp & 0x3F));
    } else if (cp < 0x10000) {
      out += (char)(0xE0 | (cp >> 12));
      out += (char)(0x80 | ((cp >> 6) & 0x3F));
      out += (char)(0x80 | (cp & 0x3F));
    } else {
      out += (char)(0xF0 | (cp >> 18));
      out += (char)(0x80 | ((cp >> 12) & 0x3F));
      out += (char)(0x80 | ((cp >> 6) & 0x3F));
      out += (char)(0x80 | (cp & 0x3F));
    }
  }

  bool hex4(uint32_t& cp) {
    if (end_ - p_ < 4) return bad("invalid \\u escape");
    cp = 0;
    for (int i = 0; i < 4; i++) {
      char h = *p_++;
      cp <<= 4;
      if (h >= '0' && h <= '9') cp |= h - '0';
      else if (h >= 'a' && h <= 'f') cp |= h - 'a' + 10;
      else if (h >= 'A' && h <= 'F') cp |= h - 'A' + 10;
      else return bad("invalid \\u escape");
    }
    return true;
  }

  bool string(std::string& out) {
    p_++;  // opening quote
    out.clear();
    while (p_ < end_) {
      char c = *p_++;
      if (c == '"') return true;
      if ((unsigned char)c < 0x20) return bad("control character in string");
      if (c != '\\') {
        out += c;
        continue;
      }
      if (p_ >= end_) break;
      char e = *p_++;
      switch (e) {
        case '"': out += '"'; break;
        case '\\': out += '\\'; break;
        case '/': out += '/'; break;
        case 'b': out += '\b'; break;
        case 'f': out += '\f'; break;
        case 'n': out += '\n'; break;
        case 'r': out += '\r'; break;
        case 't': out += '\t'; break;
        case 'u': {
          uint32_t cp;
          if (!hex4(cp)) return false;
          if (cp >= 0xD800 && cp <= 0xDBFF && end_ - p_ >= 6 && p_[0] == '\\' && p_[1] == 'u') {
            p_ += 2;
            uint32_t lo;
            if (!hex4(lo)) return false;
            if (lo >= 0xDC00 && lo <= 0xDFFF) cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
          }
          appendUtf8(out, cp);
          break;
        }
        default:
          return bad("invalid escape in string");
      }
    }
    return bad("unterminated string");
  }

  bool array(JsonValue& v, int depth) {
    p_++;
    v.type = JsonValue::ARR;
    skipWs();
    if (p_ < end_ && *p_ == ']') { p_++; return true; }
    while (true) {
      v.items.push_back(JsonValue());
      skipWs();
      if (!value(v.items.back(), depth + 1)) return false;
      skipWs();
      if (p_ >= end_) return bad("unterminated array");
      if (*p_ == ',') { p_++; continue; }
      if (*p_ == ']') { p_++; return true; }
      return bad("expected , or ] in array");
    }
  }

  bool object(JsonValue& v, int depth) {
    p_++;
    v.type = JsonValue::OBJ;
    skipWs();
    if (p_ < end_ && *p_ == '}') { p_++; return true; }
    while (true) {
      skipWs();
      if (p_ >= end_ || *p_ != '"') return bad("expected a \"key\" in object");
      std::string key;
      if (!string(key)) return false;
      skipWs();
      if (p_ >= end_ || *p_ != ':') return bad("expected : in object");
      p_++;
      skipWs();
      v.keys.push_back(key);
      v.items.push_back(JsonValue());
      if (!value(v.items.back(), depth + 1)) return false;
      skipWs();
      if (p_ >= end_) return bad("unterminated object");
      if (*p_ == ',') { p_++; continue; }
      if (*p_ == '}') { p_++; return true; }
      return bad("expected , or } in object");
    }
  }
};

inline bool jsonParse(const char* text, size_t len, JsonValue& out, std::string* err = nullptr) {
  JsonParser parser(text, len);
  return parser.parse(out, err);
}

// Escape a string for a JSON string literal (quotes, backslashes, control chars).
inline std::string jsonEscapeStd(const std::string& s) {
  std::string out;
  out.reserve(s.size() + 8);
  for (size_t i = 0; i < s.size(); i++) {
    char c = s[i];
    if (c == '\\') out += "\\\\";
    else if (c == '"') out += "\\\"";
    else if ((uint8_t)c < 0x20) {
      static const char hex[] = "0123456789abcdef";
      out += "\\u00";
      out += hex[((uint8_t)c >> 4) & 0xF];
      out += hex[(uint8_t)c & 0xF];
    } else {
      out += c;
    }
  }
  return out;
}
