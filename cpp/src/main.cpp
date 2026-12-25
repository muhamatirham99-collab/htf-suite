// htf_grid — C++17 parameter grid-search backend for the HTF Trading Suite.
//
// Protocol (matches `htf_suite.grid._run_cpp_grid`):
//   stdin : {"csv_path": "...", "base_config": {...}, "grid": {"param": [values]}, "metric": "sharpe"}
//   stdout: {"job_id", "metric", "backend": "cpp", "n_combinations", "n_completed",
//            "best": {"params", "score", "stats"} | null,
//            "results": [{"params", "score", "stats", "summary"}]}
//
// The binary is located through $HTF_CPP_BIN or PATH (`htf_grid` / `htf_grid.exe`).
// Any failure exits non-zero and the Python layer transparently falls back to
// the pure-Python reference engine.

#include <algorithm>
#include <chrono>
#include <cmath>
#include <iostream>
#include <limits>
#include <map>
#include <sstream>
#include <string>
#include <vector>

#include "backtest.hpp"
#include "engine.hpp"
#include "json.hpp"

namespace {

using htf::json::Value;

std::string read_stdin() {
    std::ostringstream ss;
    ss << std::cin.rdbuf();
    return ss.str();
}

struct Combo {
    std::map<std::string, Value> params;
};

void expand(const std::vector<std::pair<std::string, std::vector<Value>>>& axes,
            size_t depth,
            std::map<std::string, Value>& current,
            std::vector<Combo>& out) {
    if (depth == axes.size()) {
        out.push_back(Combo{current});
        return;
    }
    const auto& axis = axes[depth];
    for (const Value& v : axis.second) {
        current[axis.first] = v;
        expand(axes, depth + 1, current, out);
    }
    current.erase(axis.first);
}

Value params_to_json(const std::map<std::string, Value>& params) {
    Value obj = Value::object();
    for (const auto& kv : params) {
        obj[kv.first] = kv.second;
    }
    return obj;
}

Value score_value(double score) {
    if (!std::isfinite(score)) {
        return Value(nullptr);
    }
    return Value(score);
}

double sort_score(double score) {
    return std::isfinite(score) ? score : -std::numeric_limits<double>::infinity();
}

struct Eval {
    bool ok = false;
    Combo combo;
    double score = -std::numeric_limits<double>::infinity();
    Value stats = Value::object();
    Value summary = Value::object();
};

std::string json_string(const Value& obj, const std::string& key, const std::string& fallback) {
    const Value& v = obj.at(key);
    return v.is_string() ? v.as_string() : fallback;
}

}  // namespace

int main(int argc, char** argv) {
    for (int i = 1; i < argc; ++i) {
        const std::string arg = argv[i];
        if (arg == "--version" || arg == "-V") {
            std::cout << "{\"name\":\"htf_grid\",\"version\":\"1.0.0\",\"backend\":\"cpp\"}\n";
            return 0;
        }
        if (arg == "--help" || arg == "-h") {
            std::cout << "htf_grid 1.0.0 - C++17 grid-search backend for the HTF Trading Suite.\n"
                         "Reads a JSON request from stdin and writes JSON results to stdout.\n";
            return 0;
        }
    }

    try {
        const std::string input = read_stdin();
        if (input.empty()) {
            std::cerr << "htf_grid: empty request on stdin\n";
            return 1;
        }
        const Value request = Value::parse(input);
        if (!request.is_object()) {
            std::cerr << "htf_grid: request must be a JSON object\n";
            return 1;
        }
        const std::string csv_path = json_string(request, "csv_path", "");
        if (csv_path.empty()) {
            std::cerr << "htf_grid: missing csv_path\n";
            return 1;
        }
        const std::string metric = json_string(request, "metric", "sharpe");
        const htf::GridConfig base = htf::GridConfig::from_json(request.at("base_config"));
        base.validate();

        std::vector<std::pair<std::string, std::vector<Value>>> axes;
        const Value& grid = request.at("grid");
        if (grid.is_object()) {
            for (const auto& kv : grid.members()) {
                if (!kv.second.is_array() || kv.second.items().empty()) {
                    std::cerr << "htf_grid: grid parameter '" << kv.first << "' must be a non-empty array\n";
                    return 1;
                }
                axes.emplace_back(kv.first, kv.second.items());
            }
        }
        std::vector<Combo> combos;
        if (axes.empty()) {
            combos.push_back(Combo{});
        } else {
            std::map<std::string, Value> current;
            expand(axes, 0, current, combos);
        }

        const std::vector<htf::Candle> candles = htf::load_csv(csv_path);
        const size_t n_combos = combos.size();
        std::vector<Eval> evals(n_combos);

#ifdef _OPENMP
#pragma omp parallel for schedule(dynamic)
#endif
        for (long long idx = 0; idx < static_cast<long long>(n_combos); ++idx) {
            Eval& ev = evals[static_cast<size_t>(idx)];
            ev.combo = combos[static_cast<size_t>(idx)];
            try {
                htf::GridConfig cfg = base;
                for (const auto& kv : ev.combo.params) {
                    cfg.apply_override(kv.first, kv.second);
                }
                cfg.validate();
                const htf::PipelineOutput out = htf::run_cpp_pipeline(candles, cfg);
                ev.score = htf::metric_from_stats(out.stats, metric);
                ev.stats = htf::stats_to_json(out.stats);
                ev.summary = htf::summary_to_json(out);
                ev.ok = true;
            } catch (const std::exception& exc) {
                std::cerr << "htf_grid: skipping combination: " << exc.what() << "\n";
                ev.ok = false;
            }
        }

        std::vector<Eval> completed;
        completed.reserve(n_combos);
        for (Eval& ev : evals) {
            if (ev.ok) {
                completed.push_back(std::move(ev));
            }
        }
        std::stable_sort(completed.begin(), completed.end(), [](const Eval& a, const Eval& b) {
            const double sa = sort_score(a.score);
            const double sb = sort_score(b.score);
            if (sa != sb) {
                return sa > sb;
            }
            return params_to_json(a.combo.params).dump() < params_to_json(b.combo.params).dump();
        });

        Value results = Value::array();
        for (const Eval& ev : completed) {
            Value row = Value::object();
            row["params"] = params_to_json(ev.combo.params);
            row["score"] = score_value(ev.score);
            row["stats"] = ev.stats;
            row["summary"] = ev.summary;
            results.push_back(row);
        }

        Value response = Value::object();
        response["job_id"] = "grid_cpp";
        response["metric"] = metric;
        response["backend"] = "cpp";
        response["n_combinations"] = static_cast<int>(n_combos);
        response["n_completed"] = static_cast<int>(completed.size());
        if (completed.empty()) {
            response["best"] = Value(nullptr);
        } else {
            const Eval& top = completed.front();
            Value best = Value::object();
            best["params"] = params_to_json(top.combo.params);
            best["score"] = score_value(top.score);
            best["stats"] = top.stats;
            response["best"] = best;
        }
        response["results"] = results;
        std::cout << response.dump(-1) << "\n";
        return 0;
    } catch (const std::exception& exc) {
        std::cerr << "htf_grid: " << exc.what() << "\n";
        return 1;
    }
}
