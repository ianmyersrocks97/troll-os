package dev.hexgenie.companion;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Strict RFC 8259 recursive-descent JSON parser for JDK 17 and Android API 26+.
 * Rejects trailing tokens, duplicate object keys, non-integer prefixes, leading zeros,
 * excessive nesting depth, and malformed escapes/strings.
 */
final class MiniJson {
    private static final int MAX_DEPTH = 32;
    private final String s;
    private int p;

    private MiniJson(String s) {
        this.s = s;
        this.p = 0;
    }

    static Map<String, Object> parseObject(String text) {
        if (text == null) throw new SecurityException("Null JSON input");
        MiniJson parser = new MiniJson(text);
        parser.skipWs();
        Object val = parser.readObject(0);
        parser.skipWs();
        if (parser.p != parser.s.length()) {
            throw new SecurityException("Trailing characters after JSON object at index " + parser.p);
        }
        @SuppressWarnings("unchecked")
        Map<String, Object> map = (Map<String, Object>) val;
        return map;
    }

    private void skipWs() {
        while (p < s.length()) {
            char c = s.charAt(p);
            if (c == ' ' || c == '\t' || c == '\r' || c == '\n') p++;
            else break;
        }
    }

    private Object readValue(int depth) {
        if (depth > MAX_DEPTH) throw new SecurityException("JSON nesting exceeds limit");
        skipWs();
        if (p >= s.length()) throw new SecurityException("Unexpected end of JSON");
        char c = s.charAt(p);
        if (c == '{') return readObject(depth + 1);
        if (c == '[') return readArray(depth + 1);
        if (c == '"') return readString();
        if (c == 't') { expectLiteral("true"); return Boolean.TRUE; }
        if (c == 'f') { expectLiteral("false"); return Boolean.FALSE; }
        if (c == 'n') { expectLiteral("null"); return null; }
        if (c == '-' || (c >= '0' && c <= '9')) return readNumber();
        throw new SecurityException("Unexpected JSON token '" + c + "' at index " + p);
    }

    private void expectLiteral(String lit) {
        if (!s.startsWith(lit, p)) throw new SecurityException("Expected " + lit + " at index " + p);
        p += lit.length();
    }

    private Map<String, Object> readObject(int depth) {
        if (depth > MAX_DEPTH) throw new SecurityException("JSON nesting exceeds limit");
        if (p >= s.length() || s.charAt(p) != '{') throw new SecurityException("Expected '{' at index " + p);
        p++;
        Map<String, Object> obj = new LinkedHashMap<>();
        skipWs();
        if (p < s.length() && s.charAt(p) == '}') { p++; return obj; }
        while (true) {
            skipWs();
            if (p >= s.length() || s.charAt(p) != '"') throw new SecurityException("Expected string key at index " + p);
            String key = readString();
            if (obj.containsKey(key)) throw new SecurityException("Duplicate JSON key: " + key);
            skipWs();
            if (p >= s.length() || s.charAt(p) != ':') throw new SecurityException("Expected ':' at index " + p);
            p++;
            obj.put(key, readValue(depth));
            skipWs();
            if (p >= s.length()) throw new SecurityException("Unterminated JSON object");
            char next = s.charAt(p++);
            if (next == '}') return obj;
            if (next != ',') throw new SecurityException("Expected ',' or '}' at index " + (p - 1));
        }
    }

    private List<Object> readArray(int depth) {
        if (depth > MAX_DEPTH) throw new SecurityException("JSON nesting exceeds limit");
        p++;
        List<Object> arr = new ArrayList<>();
        skipWs();
        if (p < s.length() && s.charAt(p) == ']') { p++; return arr; }
        while (true) {
            arr.add(readValue(depth));
            skipWs();
            if (p >= s.length()) throw new SecurityException("Unterminated JSON array");
            char next = s.charAt(p++);
            if (next == ']') return arr;
            if (next != ',') throw new SecurityException("Expected ',' or ']' at index " + (p - 1));
        }
    }

    private String readString() {
        p++;
        StringBuilder sb = new StringBuilder();
        while (p < s.length()) {
            char c = s.charAt(p++);
            if (c == '"') return sb.toString();
            if (c < 0x20) throw new SecurityException("Unescaped control character in JSON string");
            if (c == '\\') {
                if (p >= s.length()) throw new SecurityException("Unterminated escape");
                char e = s.charAt(p++);
                switch (e) {
                    case '"': sb.append('"'); break;
                    case '\\': sb.append('\\'); break;
                    case '/': sb.append('/'); break;
                    case 'b': sb.append('\b'); break;
                    case 'f': sb.append('\f'); break;
                    case 'n': sb.append('\n'); break;
                    case 'r': sb.append('\r'); break;
                    case 't': sb.append('\t'); break;
                    case 'u':
                        if (p + 4 > s.length()) throw new SecurityException("Incomplete \\u escape");
                        int cp = (hexDigit(s.charAt(p)) << 12) | (hexDigit(s.charAt(p + 1)) << 8)
                                | (hexDigit(s.charAt(p + 2)) << 4) | hexDigit(s.charAt(p + 3));
                        sb.append((char) cp);
                        p += 4;
                        break;
                    default: throw new SecurityException("Invalid escape \\" + e);
                }
            } else {
                sb.append(c);
            }
        }
        throw new SecurityException("Unterminated JSON string");
    }

    private static boolean isAsciiDigit(char c) {
        return c >= '0' && c <= '9';
    }

    private static int hexDigit(char c) {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return 10 + (c - 'a');
        if (c >= 'A' && c <= 'F') return 10 + (c - 'A');
        throw new SecurityException("Bad \\u escape digit '" + c + "'");
    }

    private Number readNumber() {
        int start = p;
        if (s.charAt(p) == '-') p++;
        if (p >= s.length()) throw new SecurityException("Invalid JSON number");
        if (s.charAt(p) == '0') {
            p++;
            if (p < s.length() && isAsciiDigit(s.charAt(p))) {
                throw new SecurityException("Leading zero in JSON number");
            }
        } else if (s.charAt(p) >= '1' && s.charAt(p) <= '9') {
            while (p < s.length() && isAsciiDigit(s.charAt(p))) p++;
        } else {
            throw new SecurityException("Invalid JSON number");
        }
        boolean isFloat = false;
        if (p < s.length() && s.charAt(p) == '.') {
            isFloat = true;
            p++;
            if (p >= s.length() || !isAsciiDigit(s.charAt(p))) throw new SecurityException("Invalid JSON fraction");
            while (p < s.length() && isAsciiDigit(s.charAt(p))) p++;
        }
        if (p < s.length() && (s.charAt(p) == 'e' || s.charAt(p) == 'E')) {
            isFloat = true;
            p++;
            if (p < s.length() && (s.charAt(p) == '+' || s.charAt(p) == '-')) p++;
            if (p >= s.length() || !isAsciiDigit(s.charAt(p))) throw new SecurityException("Invalid JSON exponent");
            while (p < s.length() && isAsciiDigit(s.charAt(p))) p++;
        }
        String token = s.substring(start, p);
        try {
            return isFloat ? (Number) Double.valueOf(token) : (Number) Long.valueOf(token);
        } catch (NumberFormatException ex) {
            throw new SecurityException("JSON number out of range: " + token, ex);
        }
    }
}
