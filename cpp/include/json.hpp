// Minimal, dependency-free JSON value / parser / serializer for the HTF grid engine.
// Supports null, bool, number, string, array and object. Object keys are kept in
// sorted order (std::map) so serialized output is deterministic.
#pragma once

#include <cctype>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <iomanip>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace htf {
namespace json {

class Value {
public:
    enum class Type { Null, Bool, Number, String, Array, Object };

    Value() : type_(Type::Null), bool_(false), num_(0.0) {}
    Value(std::nullptr_t) : type_(Type::Null), bool_(false), num_(0.0) {}
    Value(bool b) : type_(Type::Bool), bool_(b), num_(0.0) {}
    Value(int i) : type_(Type::Number), bool_(false), num_(static_cast<double>(i)) {}
    Value(long long i) : type_(Type::Number), bool_(false), num_(static_cast<double>(i)) {}
    Value(double d) : type_(Type::Number), bool_(false), num_(d) {}
    Value(const char* s) : type_(Type::String), bool_(false), num_(0.0), str_(s ? s : "") {}
    Value(const std::string& s) : type_(Type::String), bool_(false), num_(0.0), str_(s) {}

    static Value array() {
        Value v;
        v.type_ = Type::Array;
        return v;
    }
    static Value object() {
        Value v;
        v.type_ = Type::Object;
        return v;
    }

    Type type() const { return type_; }
    bool is_null() const { return type_ == Type::Null; }
    bool is_bool() const { return type_ == Type::Bool; }
    bool is_number() const { return type_ == Type::Number; }
    bool is_string() const { return type_ == Type::String; }
    bool is_array() const { return type_ == Type::Array; }
    bool is_object() const { return type_ == Type::Object; }

    bool as_bool(bool fallback = false) const { return type_ == Type::Bool ? bool_ : fallback; }
    double as_number(double fallback = 0.0) const { return type_ == Type::Number ? num_ : fallback; }
    int as_int(int fallback = 0) const { return type_ == Type::Number ? static_cast<int>(num_) : fallback; }
    const std::string& as_string() const { return str_; }

    bool contains(const std::string& key) const {
        return type_ == Type::Object && obj_.find(key) != obj_.end();
    }

    const Value& at(const std::string& key) const {
        static const Value null_value;
        if (type_ != Type::Object) {
            return null_value;
        }
        auto it = obj_.find(key);
        return it == obj_.end() ? null_value : it->second;
    }

    Value& operator[](const std::string& key) {
        if (type_ != Type::Object) {
            type_ = Type::Object;
            obj_.clear();
        }
        return obj_[key];
    }

    const std::vector<Value>& items() const { return arr_; }
    std::vector<Value>& mutable_items() { return arr_; }

    void push_back(const Value& v) {
        if (type_ != Type::Array) {
            type_ = Type::Array;
            arr_.clear();
        }
        arr_.push_back(v);
    }

    const std::map<std::string, Value>& members() const { return obj_; }

    std::string dump(int indent = -1) const {
        std::ostringstream out;
        write(out, indent, 0);
        return out.str();
    }

    static Value parse(const std::string& text) {
        Parser parser(text);
        return parser.parse();
    }

private:
    Type type_;
    bool bool_;
    double num_;
    std::string str_;
    std::vector<Value> arr_;
    std::map<std::string, Value> obj_;

    static void write_string(std::ostringstream& out, const std::string& s) {
        out << '"';
        for (unsigned char c : s) {
            switch (c) {
                case '"': out << "\\\""; break;
                case '\\': out << "\\\\"; break;
                case '\b': out << "\\b"; break;
                case '\f': out << "\\f"; break;
                case '\n': out << "\\n"; break;
                case '\r': out << "\\r"; break;
                case '\t': out << "\\t"; break;
                default:
                    if (c < 0x20) {
                        out << "\\u" << std::hex << std::setw(4) << std::setfill('0') << static_cast<int>(c)
                            << std::dec << std::setfill(' ');
                    } else {
                        out << static_cast<char>(c);
                    }
            }
        }
        out << '"';
    }

    static void newline(std::ostringstream& out, int indent, int depth) {
        if (indent < 0) {
            return;
        }
        out << '\n';
        for (int i = 0; i < indent * depth; ++i) {
            out << ' ';
        }
    }

    void write(std::ostringstream& out, int indent, int depth) const {
        switch (type_) {
            case Type::Null:
                out << "null";
                break;
            case Type::Bool:
                out << (bool_ ? "true" : "false");
                break;
            case Type::Number: {
                if (!std::isfinite(num_)) {
                    out << "null";
                } else {
                    double rounded = std::round(num_);
                    if (std::fabs(num_ - rounded) < 1e-12 && std::fabs(num_) < 1e15) {
                        out << static_cast<long long>(rounded);
                    } else {
                        std::ostringstream tmp;
                        tmp << std::setprecision(15) << num_;
                        out << tmp.str();
                    }
                }
                break;
            }
            case Type::String:
                write_string(out, str_);
                break;
            case Type::Array: {
                if (arr_.empty()) {
                    out << "[]";
                    break;
                }
                out << '[';
                for (size_t i = 0; i < arr_.size(); ++i) {
                    if (i > 0) {
                        out << ',';
                    }
                    newline(out, indent, depth + 1);
                    arr_[i].write(out, indent, depth + 1);
                }
                newline(out, indent, depth);
                out << ']';
                break;
            }
            case Type::Object: {
                if (obj_.empty()) {
                    out << "{}";
                    break;
                }
                out << '{';
                bool first = true;
                for (const auto& kv : obj_) {
                    if (!first) {
                        out << ',';
                    }
                    first = false;
                    newline(out, indent, depth + 1);
                    write_string(out, kv.first);
                    out << (indent < 0 ? ":" : ": ");
                    kv.second.write(out, indent, depth + 1);
                }
                newline(out, indent, depth);
                out << '}';
                break;
            }
        }
    }

    class Parser {
    public:
        explicit Parser(const std::string& text) : s_(text), pos_(0) {}

        Value parse() {
            skip_ws();
            Value value = parse_value();
            skip_ws();
            if (pos_ != s_.size()) {
                fail("trailing characters after JSON value");
            }
            return value;
        }

    private:
        const std::string& s_;
        size_t pos_;

        [[noreturn]] void fail(const std::string& message) const {
            throw std::runtime_error("JSON parse error at byte " + std::to_string(pos_) + ": " + message);
        }

        void skip_ws() {
            while (pos_ < s_.size()) {
                char c = s_[pos_];
                if (c == ' ' || c == '\t' || c == '\n' || c == '\r') {
                    ++pos_;
                } else {
                    break;
                }
            }
        }

        char peek() const {
            if (pos_ >= s_.size()) {
                throw std::runtime_error("JSON parse error: unexpected end of input");
            }
            return s_[pos_];
        }

        bool consume(char expected) {
            if (pos_ < s_.size() && s_[pos_] == expected) {
                ++pos_;
                return true;
            }
            return false;
        }

        void expect(char expected) {
            if (!consume(expected)) {
                fail(std::string("expected '") + expected + "'");
            }
        }

        void expect_literal(const char* literal) {
            for (size_t i = 0; literal[i] != '\0'; ++i) {
                if (pos_ >= s_.size() || s_[pos_] != literal[i]) {
                    fail(std::string("expected literal ") + literal);
                }
                ++pos_;
            }
        }

        static void append_utf8(std::string& out, unsigned int cp) {
            if (cp <= 0x7F) {
                out.push_back(static_cast<char>(cp));
            } else if (cp <= 0x7FF) {
                out.push_back(static_cast<char>(0xC0 | ((cp >> 6) & 0x1F)));
                out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
            } else if (cp <= 0xFFFF) {
                out.push_back(static_cast<char>(0xE0 | ((cp >> 12) & 0x0F)));
                out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
                out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
            } else {
                out.push_back(static_cast<char>(0xF0 | ((cp >> 18) & 0x07)));
                out.push_back(static_cast<char>(0x80 | ((cp >> 12) & 0x3F)));
                out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
                out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
            }
        }

        unsigned int parse_hex4() {
            unsigned int value = 0;
            for (int i = 0; i < 4; ++i) {
                if (pos_ >= s_.size()) {
                    fail("incomplete \\u escape");
                }
                char c = s_[pos_++];
                value <<= 4;
                if (c >= '0' && c <= '9') {
                    value |= static_cast<unsigned int>(c - '0');
                } else if (c >= 'a' && c <= 'f') {
                    value |= static_cast<unsigned int>(c - 'a' + 10);
                } else if (c >= 'A' && c <= 'F') {
                    value |= static_cast<unsigned int>(c - 'A' + 10);
                } else {
                    fail("invalid hex digit in \\u escape");
                }
            }
            return value;
        }

        std::string parse_string() {
            expect('"');
            std::string out;
            while (true) {
                if (pos_ >= s_.size()) {
                    fail("unterminated string");
                }
                char c = s_[pos_++];
                if (c == '"') {
                    break;
                }
                if (c == '\\') {
                    if (pos_ >= s_.size()) {
                        fail("unterminated escape sequence");
                    }
                    char esc = s_[pos_++];
                    switch (esc) {
                        case '"': out.push_back('"'); break;
                        case '\\': out.push_back('\\'); break;
                        case '/': out.push_back('/'); break;
                        case 'b': out.push_back('\b'); break;
                        case 'f': out.push_back('\f'); break;
                        case 'n': out.push_back('\n'); break;
                        case 'r': out.push_back('\r'); break;
                        case 't': out.push_back('\t'); break;
                        case 'u': {
                            unsigned int cp = parse_hex4();
                            if (cp >= 0xD800 && cp <= 0xDBFF) {
                                // Surrogate pair: expect a following \uXXXX low surrogate.
                                if (pos_ + 1 < s_.size() && s_[pos_] == '\\' && s_[pos_ + 1] == 'u') {
                                    pos_ += 2;
                                    unsigned int low = parse_hex4();
                                    cp = 0x10000 + ((cp - 0xD800) << 10) + (low - 0xDC00);
                                }
                            }
                            append_utf8(out, cp);
                            break;
                        }
                        default:
                            fail("invalid escape sequence");
                    }
                } else {
                    out.push_back(c);
                }
            }
            return out;
        }

        Value parse_number() {
            size_t start = pos_;
            if (pos_ < s_.size() && s_[pos_] == '-') {
                ++pos_;
            }
            while (pos_ < s_.size() && std::isdigit(static_cast<unsigned char>(s_[pos_]))) {
                ++pos_;
            }
            if (pos_ < s_.size() && s_[pos_] == '.') {
                ++pos_;
                while (pos_ < s_.size() && std::isdigit(static_cast<unsigned char>(s_[pos_]))) {
                    ++pos_;
                }
            }
            if (pos_ < s_.size() && (s_[pos_] == 'e' || s_[pos_] == 'E')) {
                ++pos_;
                if (pos_ < s_.size() && (s_[pos_] == '+' || s_[pos_] == '-')) {
                    ++pos_;
                }
                while (pos_ < s_.size() && std::isdigit(static_cast<unsigned char>(s_[pos_]))) {
                    ++pos_;
                }
            }
            if (pos_ == start) {
                fail("invalid number");
            }
            std::string token = s_.substr(start, pos_ - start);
            char* end_ptr = nullptr;
            double value = std::strtod(token.c_str(), &end_ptr);
            if (end_ptr == token.c_str()) {
                fail("invalid number token");
            }
            return Value(value);
        }

        Value parse_value() {
            skip_ws();
            char c = peek();
            if (c == '{') {
                return parse_object();
            }
            if (c == '[') {
                return parse_array();
            }
            if (c == '"') {
                return Value(parse_string());
            }
            if (c == 't') {
                expect_literal("true");
                return Value(true);
            }
            if (c == 'f') {
                expect_literal("false");
                return Value(false);
            }
            if (c == 'n') {
                expect_literal("null");
                return Value(nullptr);
            }
            if (c == '-' || (c >= '0' && c <= '9')) {
                return parse_number();
            }
            fail("unexpected character");
        }

        Value parse_array() {
            expect('[');
            Value arr = Value::array();
            skip_ws();
            if (consume(']')) {
                return arr;
            }
            while (true) {
                arr.push_back(parse_value());
                skip_ws();
                if (consume(']')) {
                    break;
                }
                expect(',');
            }
            return arr;
        }

        Value parse_object() {
            expect('{');
            Value obj = Value::object();
            skip_ws();
            if (consume('}')) {
                return obj;
            }
            while (true) {
                skip_ws();
                std::string key = parse_string();
                skip_ws();
                expect(':');
                obj[key] = parse_value();
                skip_ws();
                if (consume('}')) {
                    break;
                }
                expect(',');
            }
            return obj;
        }
    };
};

}  // namespace json
}  // namespace htf
