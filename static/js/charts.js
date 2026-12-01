/* FreightDesk Apache ECharts 5 theme & initialization helpers */
(function () {
  function readJson(id) {
    var el = document.getElementById(id);
    if (!el) return null;
    try {
      return JSON.parse(el.textContent);
    } catch (e) {
      return null;
    }
  }

  function themePalette() {
    var dark = document.documentElement.getAttribute("data-theme") === "dark";
    return {
      dark: dark,
      ink: dark ? "#eae8e3" : "#1c1b19",
      muted: dark ? "#a6a39a" : "#5a5852",
      grid: dark ? "#272623" : "#efece6",
      border: dark ? "#2e2d2a" : "#e4e2dc",
      accent: dark ? "#228b96" : "#0e5a63",
      danger: dark ? "#f06055" : "#b42318",
      success: dark ? "#5cb860" : "#2e7d32",
      warn: dark ? "#f79009" : "#b54708",
      bandFill: dark ? "rgba(34, 139, 150, 0.18)" : "rgba(14, 90, 99, 0.14)",
      monsoonFill: dark ? "rgba(34, 139, 150, 0.08)" : "rgba(14, 90, 99, 0.06)",
    };
  }

  var instances = [];

  function registerChart(el, option) {
    if (!el || typeof echarts === "undefined") return null;
    var existing = echarts.getInstanceByDom(el);
    if (existing) existing.dispose();
    var chart = echarts.init(el);
    chart.setOption(option);
    instances.push(chart);
    return chart;
  }

  window.addEventListener("resize", function () {
    instances.forEach(function (c) {
      if (c && !c.isDisposed()) c.resize();
    });
  });

  function initDeskChart() {
    var el = document.getElementById("desk-bdi-chart");
    var data = readJson("desk-chart-data");
    if (!el || !data) return;
    var p = themePalette();
    var yType = el.getAttribute("data-scale") === "log" ? "log" : "value";

    var bandDiff = data.p90.map(function (v, idx) {
      if (v === null || data.p10[idx] === null) return null;
      return +(v - data.p10[idx]).toFixed(1);
    });

    var option = {
      animation: false,
      grid: { left: 56, right: 24, top: 28, bottom: 56 },
      tooltip: {
        trigger: "axis",
        backgroundColor: p.dark ? "#1c1c1a" : "#ffffff",
        borderColor: p.border,
        textStyle: { color: p.ink, fontFamily: "IBM Plex Mono, monospace", fontSize: 11 },
      },
      legend: {
        top: 0,
        left: 52,
        textStyle: { color: p.muted, fontSize: 11 },
        data: ["Actual BDI", "Walk-forward Backtest", "Forecast Median (P50)", "80% Band"],
      },
      xAxis: {
        type: "category",
        data: data.months,
        axisLine: { lineStyle: { color: p.border } },
        axisLabel: { color: p.muted, fontSize: 10, fontFamily: "IBM Plex Mono" },
      },
      yAxis: {
        type: yType,
        min: yType === "log" ? 250 : 0,
        axisLabel: { color: p.muted, fontSize: 10, fontFamily: "IBM Plex Mono" },
        splitLine: { lineStyle: { color: p.grid } },
      },
      dataZoom: [
        { type: "inside", start: 65, end: 100 },
        { type: "slider", height: 18, bottom: 8, start: 65, end: 100, borderColor: p.border },
      ],
      series: [
        {
          name: "Actual BDI",
          type: "line",
          data: data.actual,
          showSymbol: false,
          lineStyle: { color: p.ink, width: 1.8 },
          itemStyle: { color: p.ink },
          markArea: {
            silent: true,
            itemStyle: { color: p.monsoonFill },
            data: data.monsoon_areas || [],
          },
        },
        {
          name: "Walk-forward Backtest",
          type: "line",
          data: data.backtest,
          showSymbol: false,
          lineStyle: { color: p.muted, width: 1.4, type: "dotted" },
          itemStyle: { color: p.muted },
        },
        {
          name: "BandBase",
          type: "line",
          data: data.p10,
          stack: "confband",
          lineStyle: { opacity: 0 },
          symbol: "none",
          silent: true,
          tooltip: { show: false },
        },
        {
          name: "80% Band",
          type: "line",
          data: bandDiff,
          stack: "confband",
          lineStyle: { opacity: 0 },
          areaStyle: { color: p.bandFill },
          symbol: "none",
        },
        {
          name: "Forecast Median (P50)",
          type: "line",
          data: data.p50,
          symbol: "circle",
          symbolSize: 5,
          lineStyle: { color: p.accent, width: 2.2 },
          itemStyle: { color: p.accent },
        },
      ],
    };

    var chart = registerChart(el, option);
    document.querySelectorAll("[data-scale-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var mode = btn.getAttribute("data-scale-toggle");
        el.setAttribute("data-scale", mode);
        document.querySelectorAll("[data-scale-toggle]").forEach(function (b) {
          b.classList.toggle("is-selected", b === btn);
        });
        if (chart) {
          chart.setOption({ yAxis: { type: mode === "log" ? "log" : "value", min: mode === "log" ? 250 : 0 } });
        }
      });
    });
  }

  function initShapChart() {
    var el = document.getElementById("desk-shap-chart");
    var data = readJson("desk-shap-data");
    if (!el || !data || !data.length) return;
    var p = themePalette();
    var horizon = el.getAttribute("data-horizon") || "1";
    var reversed = data.slice().reverse();
    registerChart(el, {
      animation: false,
      grid: { left: 155, right: 24, top: 8, bottom: 44 },
      tooltip: {
        trigger: "axis",
        valueFormatter: function (val) { return (val >= 0 ? "+" : "") + val + " pts"; },
      },
      xAxis: {
        type: "value",
        minInterval: 1,
        name: "Impact on " + horizon + "M BDI forecast (index pts)",
        nameLocation: "middle",
        nameGap: 26,
        nameTextStyle: { color: p.muted, fontSize: 11, fontFamily: "IBM Plex Sans, sans-serif" },
        axisLabel: { color: p.muted, fontSize: 10, fontFamily: "IBM Plex Mono" },
        splitLine: { lineStyle: { color: p.grid } },
      },
      yAxis: {
        type: "category",
        data: reversed.map(function (d) { return d.label; }),
        axisLabel: { color: p.ink, fontSize: 11 },
        axisLine: { lineStyle: { color: p.border } },
      },
      series: [{
        type: "bar",
        barWidth: 14,
        data: reversed.map(function (d) {
          return {
            value: d.points,
            itemStyle: { color: d.points >= 0 ? p.danger : p.success },
          };
        }),
      }],
    });
  }

  function initStrategyChart() {
    var el = document.getElementById("strategy-cum-chart");
    var data = readJson("strategy-chart-data");
    if (!el || !data) return;
    var p = themePalette();
    var isInr = data.currency === "INR";
    var fx = Number(data.usd_inr || 95.5);
    var scale = isInr ? function (v) { return +((v * fx) / 1e7).toFixed(2); } : function (v) { return +(v / 1e6).toFixed(2); };
    var p10 = data.spot_p10.map(scale);
    var p50 = data.spot_p50.map(scale);
    var p90 = data.spot_p90.map(scale);
    var fixed = data.fixed.map(scale);
    var diff = p90.map(function (v, idx) {
      return +(v - p10[idx]).toFixed(2);
    });
    registerChart(el, {
      animation: false,
      grid: { left: 72, right: 20, top: 32, bottom: 32 },
      tooltip: {
        trigger: "axis",
        valueFormatter: function (val) {
          if (val === null || val === undefined) return "—";
          return isInr ? ("₹" + Number(val).toFixed(2) + " Cr") : ("$" + Number(val).toFixed(2) + "M");
        },
      },
      legend: { top: 0, textStyle: { color: p.muted, fontSize: 11 } },
      xAxis: {
        type: "category",
        data: data.months,
        axisLabel: { color: p.muted, fontSize: 10, fontFamily: "IBM Plex Mono" },
      },
      yAxis: {
        type: "value",
        axisLabel: {
          color: p.muted,
          fontSize: 10,
          fontFamily: "IBM Plex Mono",
          formatter: function (v) { return isInr ? ("₹" + Number(v).toFixed(1) + " Cr") : ("$" + Number(v).toFixed(1) + "M"); },
        },
        splitLine: { lineStyle: { color: p.grid } },
      },
      series: [
        { name: "SpotBase", type: "line", stack: "spotband", data: p10, lineStyle: { opacity: 0 }, symbol: "none", silent: true, tooltip: { show: false } },
        { name: "Spot P10-P90", type: "line", stack: "spotband", data: diff, lineStyle: { opacity: 0 }, areaStyle: { color: p.bandFill }, symbol: "none" },
        { name: "Cumulative Spot (P50)", type: "line", data: p50, lineStyle: { color: p.ink, width: 2 }, itemStyle: { color: p.ink } },
        { name: "Cumulative Fixed Period", type: "line", data: fixed, lineStyle: { color: p.accent, width: 2, type: "dashed" }, itemStyle: { color: p.accent } },
      ],
    });
  }

  function initScenarioChart() {
    var el = document.getElementById("scenario-overlay-chart");
    var data = readJson("scenario-chart-data");
    if (!el || !data) return;
    var p = themePalette();
    registerChart(el, {
      animation: false,
      grid: { left: 56, right: 20, top: 32, bottom: 32 },
      tooltip: { trigger: "axis" },
      legend: { top: 0, textStyle: { color: p.muted, fontSize: 11 } },
      xAxis: { type: "category", data: data.labels, axisLabel: { color: p.muted, fontSize: 11 } },
      yAxis: { type: "value", axisLabel: { color: p.muted, fontSize: 10, fontFamily: "IBM Plex Mono" }, splitLine: { lineStyle: { color: p.grid } } },
      series: [
        { name: "Baseline P50", type: "line", data: data.baseline, lineStyle: { color: p.muted, width: 2, type: "dashed" }, itemStyle: { color: p.muted } },
        { name: "Shocked Scenario P50", type: "line", data: data.shocked, lineStyle: { color: p.accent, width: 2.4 }, itemStyle: { color: p.accent } },
      ],
    });
  }

  function initModelResidualsChart() {
    var el = document.getElementById("model-residuals-chart");
    var data = readJson("model-residuals-data");
    if (!el || !data) return;
    var p = themePalette();
    registerChart(el, {
      animation: false,
      grid: { left: 56, right: 20, top: 28, bottom: 36 },
      tooltip: { trigger: "axis" },
      legend: { top: 0, textStyle: { color: p.muted, fontSize: 11 } },
      xAxis: { type: "category", data: data.months, axisLabel: { color: p.muted, fontSize: 10, fontFamily: "IBM Plex Mono" } },
      yAxis: { type: "value", axisLabel: { color: p.muted, fontSize: 10, fontFamily: "IBM Plex Mono", formatter: "{value}%" }, splitLine: { lineStyle: { color: p.grid } } },
      series: [
        { name: "Ensemble % Error", type: "bar", data: data.pct_errors, itemStyle: { color: p.accent } },
      ],
    });
  }

  function bootAll() {
    initDeskChart();
    initShapChart();
    initStrategyChart();
    initScenarioChart();
    initModelResidualsChart();
  }

  window.bootFreightDeskCharts = bootAll;
  document.addEventListener("DOMContentLoaded", bootAll);
  document.addEventListener("htmx:afterSwap", bootAll);
})();
