/* Client-side runtime shim active ONLY in the static Netlify export (window.FREIGHTDESK_STATIC === true) */
(function () {
  if (!window.FREIGHTDESK_STATIC) return;

  function getPref(key, fallback) {
    try { return localStorage.getItem(key) || fallback; } catch (e) { return fallback; }
  }
  function setPref(key, val) {
    try { localStorage.setItem(key, val); } catch (e) {}
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    var btn = document.querySelector('form[action="/theme/"] button');
    if (btn) btn.textContent = theme === "dark" ? "Light" : "Dark";
  }

  function fmtInr(num) {
    var sign = num < 0 ? "-" : "";
    var s = Math.round(Math.abs(num)).toString();
    if (s.length <= 3) return sign + "₹" + s;
    var last3 = s.slice(-3);
    var rest = s.slice(0, -3);
    var parts = [];
    while (rest.length > 2) {
      parts.unshift(rest.slice(-2));
      rest = rest.slice(0, -2);
    }
    if (rest) parts.unshift(rest);
    return sign + "₹" + parts.join(",") + "," + last3;
  }

  function fmtUsd(num, dec) {
    var d = dec === undefined ? 2 : dec;
    var sign = num < 0 ? "-" : "";
    return sign + "$" + Math.abs(num).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
  }

  function fmtComma(num) {
    return Math.round(num).toLocaleString("en-US");
  }

  // Apply saved theme immediately
  var savedTheme = getPref("fd_theme", "light");
  applyTheme(savedTheme);

  document.addEventListener("DOMContentLoaded", function () {
    // Theme toggle without POST
    var themeForm = document.querySelector('form[action="/theme/"]');
    if (themeForm) {
      themeForm.addEventListener("submit", function (e) {
        e.preventDefault();
        var next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
        setPref("fd_theme", next);
        applyTheme(next);
        if (window.bootFreightDeskCharts) window.bootFreightDeskCharts();
      });
    }

    // Horizon & Currency topbar routing between pre-rendered static snapshots
    var prefCurrency = getPref("fd_currency", "USD");
    var prefHorizon = getPref("fd_horizon", "1");

    function staticRouteFor(path, horizon, currency) {
      var clean = path.replace(/^\/inr/, "") || "/";
      var isInr = currency === "INR";
      if (clean === "/" || clean === "/3m/" || clean === "/index.html") {
        clean = (horizon === "3") ? "/3m/" : "/";
      } else if (clean.indexOf("/model/") === 0) {
        var isEarly = clean.indexOf("early") !== -1;
        if (isEarly) clean = (horizon === "3") ? "/model/early-3m/" : "/model/early/";
        else clean = (horizon === "3") ? "/model/3m/" : "/model/";
      }
      if (isInr) {
        return "/inr" + (clean === "/" ? "/" : clean);
      }
      return clean;
    }

    // Sync active button state
    document.querySelectorAll('form[action="/preferences/"] button[name="horizon"]').forEach(function (b) {
      b.classList.toggle("is-selected", b.value === prefHorizon);
    });
    document.querySelectorAll('form[action="/preferences/"] button[name="currency"]').forEach(function (b) {
      b.classList.toggle("is-selected", b.value === prefCurrency);
    });

    // Redirect on load only if static snapshot differs from stored pref
    var curPath = window.location.pathname;
    var expectedPath = staticRouteFor(curPath, prefHorizon, prefCurrency);
    if (curPath !== expectedPath && curPath.indexOf("/procurement/cell") === -1) {
      // Only auto-redirect for main pages where INR/horizon variants exist
      if (["/", "/3m/", "/inr/", "/inr/3m/", "/voyage/", "/inr/voyage/", "/strategy/", "/inr/strategy/", "/procurement/", "/inr/procurement/", "/scenarios/", "/inr/scenarios/", "/model/", "/model/3m/", "/model/early/", "/model/early-3m/", "/inr/model/", "/inr/model/3m/", "/inr/model/early/", "/inr/model/early-3m/", "/data/", "/inr/data/"].indexOf(expectedPath) !== -1) {
        window.location.replace(expectedPath);
        return;
      }
    }

    document.querySelectorAll('form[action="/preferences/"]').forEach(function (form) {
      form.addEventListener("submit", function (e) {
        e.preventDefault();
        var sub = document.activeElement;
        if (sub && sub.name === "horizon") {
          prefHorizon = sub.value;
          setPref("fd_horizon", prefHorizon);
        } else if (sub && sub.name === "currency") {
          prefCurrency = sub.value;
          setPref("fd_currency", prefCurrency);
        }
        window.location.href = staticRouteFor(window.location.pathname, prefHorizon, prefCurrency);
      });
    });

    // Fix /model/ schedule switcher links in static mode
    document.querySelectorAll('a[href*="?schedule="]').forEach(function (a) {
      a.addEventListener("click", function (e) {
        e.preventDefault();
        var isEarly = a.getAttribute("href").indexOf("early_2005") !== -1;
        var base = isEarly ? (prefHorizon === "3" ? "/model/early-3m/" : "/model/early/") : (prefHorizon === "3" ? "/model/3m/" : "/model/");
        window.location.href = (prefCurrency === "INR" ? "/inr" : "") + base;
      });
    });

    // Fix /procurement/ cell clicks to point to static cell HTML (+ /inr suffix if INR)
    document.querySelectorAll("[hx-get^='/procurement/cell/']").forEach(function (td) {
      var url = td.getAttribute("hx-get");
      if (prefCurrency === "INR") {
        td.setAttribute("hx-get", "/inr" + url);
      }
    });

    // Disable backend-only Retrain / Data Upsert / Admin cleanly in static build
    document.querySelectorAll('a[href="/admin/"]').forEach(function (a) {
      a.textContent = "Admin Config (Local Only)";
      a.title = "Django Admin edits SQLite locally; static Netlify build is read-only.";
      a.addEventListener("click", function (e) {
        e.preventDefault();
        alert("Django Admin requires running the local Django server (`make run`).");
      });
    });

    var retrainForm = document.querySelector('form[action="/data/retrain/"]');
    if (retrainForm) {
      retrainForm.addEventListener("submit", function (e) {
        e.preventDefault();
        alert("Background LightGBM/SARIMAX retraining runs on the local Django server (`make run`).");
      });
    }

    // Load static bundle for client-side calculators (/voyage/, /strategy/, /scenarios/, /data/)
    fetch("/static/data/static_bundle.json")
      .then(function (r) { return r.json(); })
      .then(function (bundle) {
        wireStaticDataPage(bundle);
        wireStaticVoyagePage(bundle, prefCurrency);
        wireStaticStrategyPage(bundle, prefCurrency);
        wireStaticScenariosPage(bundle, prefCurrency);
      })
      .catch(function () {});
  });

  function wireStaticDataPage(bundle) {
    var dataForm = document.querySelector('form[action="/data/"]');
    if (dataForm) {
      dataForm.addEventListener("submit", function (e) {
        e.preventDefault();
        alert("Database upsert requires the local Django server (`make run`). On Netlify you can filter rows and export CSV.");
      });
    }
    var searchForm = document.querySelector('form[action="/data/"][method="get"]');
    if (searchForm) {
      searchForm.addEventListener("submit", function (e) {
        e.preventDefault();
        var q = (searchForm.querySelector('input[name="q"]').value || "").trim().toLowerCase();
        document.querySelectorAll("table.data-table tbody tr").forEach(function (tr) {
          var monthTxt = (tr.cells[0] ? tr.cells[0].textContent : "").toLowerCase();
          tr.style.display = (!q || monthTxt.indexOf(q) !== -1) ? "" : "none";
        });
      });
    }
  }

  function calcVoyage(inp) {
    var tce = (inp.tceOverride && inp.tceOverride > 0) ? inp.tceOverride : (inp.bdi * inp.tceRatio);
    var vlsfo = (inp.vlsfoOverride && inp.vlsfoOverride > 0) ? inp.vlsfoOverride : (inp.brent * inp.vlsfoRatio);
    var seaDays = (inp.distanceNm / (inp.speedKn * 24.0)) * inp.posFactor;
    var portDays = inp.portDays;
    var voyageDays = seaDays + portDays;
    var hireCost = tce * voyageDays;
    var bunkerCost = (seaDays * inp.seaCons + portDays * inp.portCons) * vlsfo;
    var totalVoyageCost = hireCost + bunkerCost + inp.portCost;
    var freight = totalVoyageCost / inp.cargo;
    var insurance = (inp.fob + freight) * (inp.insPct / 100.0);
    var demRisk = (inp.demDays * inp.demRate) / inp.cargo;
    var landedUsd = inp.fob + freight + insurance + inp.portHandling + inp.lightering + demRisk;
    var landedInr = landedUsd * inp.fx;
    return {
      tce: tce, vlsfo: vlsfo, seaDays: seaDays, portDays: portDays, voyageDays: voyageDays,
      hireCost: hireCost, bunkerCost: bunkerCost, portCost: inp.portCost, totalVoyageCost: totalVoyageCost,
      freight: freight, fob: inp.fob, insurance: insurance, portHandling: inp.portHandling,
      lightering: inp.lightering, demRisk: demRisk, landedUsd: landedUsd, landedInr: landedInr,
      totalParcelUsd: landedUsd * inp.cargo, totalParcelInrCr: (landedInr * inp.cargo) / 1e7,
    };
  }

  function wireStaticVoyagePage(bundle, currency) {
    var form = document.querySelector('form[action="/voyage/"]');
    if (!form) return;
    var isInr = currency === "INR";
    var fx = bundle.latest.usd_inr;
    var mCur = function (u, d) { return isInr ? fmtInr(u * fx) : fmtUsd(u, d); };
    var mPar = function (u) { return isInr ? ("₹" + ((u * fx) / 1e7).toFixed(2) + " Cr") : fmtUsd(u, 0); };

    form.removeAttribute("hx-post");
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var lpId = form.querySelector("#id_load_port").value;
      var dpId = form.querySelector("#id_discharge_port").value;
      var vcId = form.querySelector("#id_vessel_class").value;
      var lp = bundle.ports[lpId];
      var dp = bundle.ports[dpId];
      var vc = bundle.vessels[vcId];
      var route = bundle.routes[lp.code + ":" + dp.code];
      if (!route) return;

      var arrMonth = parseInt(form.querySelector("#id_arrival_month").value, 10) || 11;
      var bdiSrc = form.querySelector("#id_bdi_source").value;
      var bdiVal = bundle.latest.bdi;
      if (bdiSrc === "fc_1m") bdiVal = bundle.fc_1m.p50;
      else if (bdiSrc === "fc_3m") bdiVal = bundle.fc_3m.p50;
      else if (bdiSrc === "custom") bdiVal = parseFloat(form.querySelector("#id_custom_bdi").value) || bundle.latest.bdi;

      var reqCargo = parseFloat(form.querySelector("#id_cargo_tonnes").value) || vc.default_cargo;
      var effCargo = dp.max_cargo ? Math.min(reqCargo, dp.max_cargo) : reqCargo;
      var fob = parseFloat(form.querySelector("#id_fob_usd_mt").value) || lp.default_fob;
      var posFactor = parseFloat(form.querySelector("#id_positioning_factor").value) || 1.0;
      var tceOv = parseFloat(form.querySelector("#id_tce_override_usd_day").value) || null;
      var vlsfoOv = parseFloat(form.querySelector("#id_vlsfo_override_usd_mt").value) || null;
      var portCostOv = parseFloat(form.querySelector("#id_port_cost_override_usd").value) || vc.default_port_cost;

      var ass = bundle.assumption;
      var demDays = ([6,7,8,9].indexOf(arrMonth) !== -1) ? ass.monsoon_dem_days : (([10,11,12].indexOf(arrMonth) !== -1) ? ass.cyclone_dem_days : ass.normal_dem_days);
      var demRate = ass.dem_rates[vc.code] || 15500;
      var lightering = (dp.code === "haldia" && vc.code === "supramax") ? 3.5 : 0.0;

      var res = calcVoyage({
        bdi: bdiVal, brent: bundle.latest.brent, fx: fx, distanceNm: route.distance_nm,
        cargo: effCargo, fob: fob, speedKn: vc.speed_kn, seaCons: vc.sea_cons, portCons: vc.port_cons,
        tceRatio: vc.tce_ratio, portCost: portCostOv, portDays: lp.base_port_days + dp.base_port_days,
        portHandling: dp.port_handling, vlsfoRatio: ass.vlsfo_brent_ratio, insPct: ass.insurance_pct,
        demDays: demDays, demRate: demRate, posFactor: posFactor, lightering: lightering,
        tceOverride: tceOv, vlsfoOverride: vlsfoOv,
      });

      var panel = document.getElementById("voyage-result-panel");
      if (panel) {
        var kpis = panel.querySelectorAll(".kpi-value");
        var subs = panel.querySelectorAll(".kpi-sub");
        if (kpis.length >= 4) {
          kpis[0].textContent = mCur(res.freight, 2) + "/t";
          subs[0].textContent = "TCE " + mCur(res.tce, 0) + "/d · " + res.voyageDays.toFixed(1) + " days";
          kpis[1].textContent = fmtUsd(res.landedUsd, 2) + "/t";
          subs[1].textContent = "Parcel " + fmtComma(effCargo) + " mt · " + route.cargo_label;
          kpis[2].textContent = fmtInr(res.landedInr) + "/t";
          subs[2].textContent = "Total Parcel " + mPar(res.totalParcelUsd);
          kpis[3].textContent = mCur(res.vlsfo, 0) + "/t";
          subs[3].textContent = "VLSFO · " + demDays.toFixed(1) + "d weather dem";
        }
        var rows = panel.querySelectorAll("tbody tr");
        if (rows.length >= 9) {
          // Update key waterfall cells cleanly
          rows[0].cells[3].textContent = fmtUsd(res.fob, 2);
          rows[0].cells[4].textContent = fmtInr(res.fob * fx);
          rows[1].cells[2].textContent = mPar(res.hireCost);
          rows[2].cells[2].textContent = mPar(res.bunkerCost);
          rows[3].cells[2].textContent = mPar(res.portCost);
          rows[4].cells[2].innerHTML = "<strong>" + mPar(res.totalVoyageCost) + "</strong>";
          rows[4].cells[3].innerHTML = "<strong>" + fmtUsd(res.freight, 2) + "</strong>";
          rows[4].cells[4].innerHTML = "<strong>" + fmtInr(res.freight * fx) + "</strong>";
          var lastIdx = rows.length - 1;
          rows[lastIdx].cells[2].textContent = mPar(res.totalParcelUsd);
          rows[lastIdx].cells[3].textContent = fmtUsd(res.landedUsd, 2);
          rows[lastIdx].cells[4].textContent = fmtInr(res.landedInr);
        }
      }
    });
  }

  function wireStaticStrategyPage(bundle, currency) {
    var form = document.querySelector('form[action="/strategy/"]');
    if (!form) return;
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var fixedTce = parseFloat(form.querySelector("#id_fixed_period_tce_usd_day").value) || 26000;
      var cfrQuote = parseFloat(form.querySelector("#id_supplier_cfr_quote_usd_mt").value) || 230;
      var fob = parseFloat(form.querySelector("#id_fob_usd_mt").value) || 215;
      var cargo = parseFloat(form.querySelector("#id_cargo_tonnes").value) || 160000;
      var vcId = form.querySelector("#id_vessel_class").value;
      var vc = bundle.vessels[vcId];
      var routeText = form.querySelector("#id_route").selectedOptions[0].textContent;
      var dist = 4580;
      Object.keys(bundle.routes).forEach(function (k) {
        if (routeText.indexOf(bundle.routes[k].load_name) !== -1 && routeText.indexOf(bundle.routes[k].discharge_name) !== -1) {
          dist = bundle.routes[k].distance_nm;
        }
      });
      var fx = bundle.latest.usd_inr;
      var ass = bundle.assumption;
      var resSpot1 = calcVoyage({
        bdi: bundle.fc_1m.p50, brent: bundle.latest.brent, fx: fx, distanceNm: dist,
        cargo: cargo, fob: fob, speedKn: vc.speed_kn, seaCons: vc.sea_cons, portCons: vc.port_cons,
        tceRatio: vc.tce_ratio, portCost: vc.default_port_cost, portDays: 7.0, portHandling: 6.2,
        vlsfoRatio: ass.vlsfo_brent_ratio, insPct: ass.insurance_pct, demDays: 3.5, demRate: ass.dem_rates[vc.code] || 24000,
        posFactor: 1.0, lightering: 0.0
      });
      var spread = cfrQuote - (fob + resSpot1.freight);
      var cfrTable = document.querySelectorAll(".grid-equal-2 .panel")[1];
      if (cfrTable) {
        var r = cfrTable.querySelectorAll("tbody tr");
        var m = function (v, d) { return currency === "INR" ? fmtInr(v * fx) : fmtUsd(v, d); };
        r[0].cells[1].innerHTML = "<strong>" + m(cfrQuote, 2) + "/t</strong>";
        r[1].cells[1].textContent = m(fob + resSpot1.freight, 2) + "/t";
        r[2].cells[1].textContent = (spread >= 0 ? "+" : "-") + m(Math.abs(spread), 2) + "/t";
        r[3].cells[1].textContent = currency === "INR" ? ("₹" + ((spread * cargo * fx) / 1e7).toFixed(2) + " Cr") : fmtUsd(spread * cargo, 0);
      }
    });
  }

  function wireStaticScenariosPage(bundle, currency) {
    var form = document.querySelector('form[action="/scenarios/"]');
    if (!form) return;
    var fxBase = bundle.latest.usd_inr;
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var brentPct = parseFloat(form.querySelector("#id_brent_pct").value) || 0;
      var fxPct = parseFloat(form.querySelector("#id_usd_inr_pct").value) || 0;
      var coalPct = parseFloat(form.querySelector("#id_coal_pct").value) || 0;
      var orePct = parseFloat(form.querySelector("#id_iron_ore_pct").value) || 0;
      var monsoon = form.querySelector("#id_monsoon").value;

      // Approximate log-return elastic sensitivity calibrated around current ensemble
      var sens1m = 0.0022 * brentPct - 0.0035 * fxPct + 0.0014 * orePct - 0.0005 * coalPct + (monsoon === "on" ? 0.015 : (monsoon === "off" ? -0.01 : 0));
      var sens3m = 0.0015 * brentPct - 0.0018 * fxPct + 0.0020 * orePct - 0.0009 * coalPct + (monsoon === "on" ? 0.02 : 0);

      var s1 = Math.max(400, bundle.fc_1m.p50 * Math.exp(sens1m));
      var s3 = Math.max(400, bundle.fc_3m.p50 * Math.exp(sens3m));
      var d1 = s1 - bundle.fc_1m.p50;
      var d3 = s3 - bundle.fc_3m.p50;

      var tbl = document.querySelector("#scenario-overlay-chart").parentElement.querySelector("table tbody");
      if (tbl) {
        tbl.rows[0].cells[2].innerHTML = "<strong>" + fmtComma(s1) + " pts</strong>";
        tbl.rows[0].cells[4].textContent = (d1 >= 0 ? "+" : "") + d1.toFixed(1) + " pts";
        tbl.rows[1].cells[2].innerHTML = "<strong>" + fmtComma(s3) + " pts</strong>";
        tbl.rows[1].cells[4].textContent = (d3 >= 0 ? "+" : "") + d3.toFixed(1) + " pts";

        var fxNew = fxBase * (1 + fxPct / 100);
        var brentNew = bundle.latest.brent * (1 + brentPct / 100);
        var fobNew = 215 * (1 + coalPct / 100);
        var resBase = calcVoyage({ bdi: bundle.fc_1m.p50, brent: bundle.latest.brent, fx: fxBase, distanceNm: 4580, cargo: 160000, fob: 215, speedKn: 13.8, seaCons: 54, portCons: 5, tceRatio: 10.2, portCost: 265000, portDays: 7, portHandling: 6.2, vlsfoRatio: 7.25, insPct: 0.15, demDays: 4.5, demRate: 24000, posFactor: 1, lightering: 0 });
        var resShock = calcVoyage({ bdi: s1, brent: brentNew, fx: fxNew, distanceNm: 4580, cargo: 160000, fob: fobNew, speedKn: 13.8, seaCons: 54, portCons: 5, tceRatio: 10.2, portCost: 265000, portDays: 7, portHandling: 6.2, vlsfoRatio: 7.25, insPct: 0.15, demDays: 4.5, demRate: 24000, posFactor: 1, lightering: 0 });
        var dLanded = resShock.landedUsd - resBase.landedUsd;
        tbl.rows[2].cells[2].innerHTML = "<strong>" + (currency === "INR" ? fmtInr(resShock.landedInr) : fmtUsd(resShock.landedUsd, 2)) + "/t</strong>";
        tbl.rows[2].cells[3].textContent = "VLSFO " + (currency === "INR" ? fmtInr(resShock.vlsfo * fxNew) : fmtUsd(resShock.vlsfo, 0)) + "/t";
        tbl.rows[2].cells[4].textContent = (dLanded >= 0 ? "+" : "-") + (currency === "INR" ? fmtInr(Math.abs(resShock.landedInr - resBase.landedInr)) : fmtUsd(Math.abs(dLanded), 2)) + "/t";
      }

      var chartEl = document.getElementById("scenario-overlay-chart");
      if (chartEl && typeof echarts !== "undefined") {
        var inst = echarts.getInstanceByDom(chartEl);
        if (inst) {
          inst.setOption({ series: [{}, { data: [bundle.latest.bdi, +s1.toFixed(1), +s3.toFixed(1)] }] });
        }
      }
    });
  }
})();
