(function () {
  "use strict";

  var root = document.documentElement;
  var search = document.getElementById("global-search");
  var searchBox = document.getElementById("search-box");
  var sidebar = document.getElementById("sidebar");
  var scrim = document.getElementById("sidebar-scrim");

  function filterPage(query) {
    var needle = query.trim().toLowerCase();
    document.querySelectorAll("[data-searchable]").forEach(function (item) {
      item.hidden = Boolean(needle) && !item.textContent.toLowerCase().includes(needle);
    });
  }

  if (search) search.addEventListener("input", function () { filterPage(search.value); });
  var searchTrigger = document.getElementById("search-trigger");
  if (searchTrigger && searchBox) {
    searchTrigger.addEventListener("click", function () {
      searchBox.classList.toggle("open");
      if (searchBox.classList.contains("open")) search.focus();
    });
  }
  document.addEventListener("keydown", function (event) {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      if (searchBox) searchBox.classList.add("open");
      if (search) search.focus();
    }
    if (event.key === "Escape" && sidebar) closeSidebar();
  });

  var menuButton = document.getElementById("menu-trigger");
  function closeSidebar() {
    if (sidebar) sidebar.classList.remove("sidebar-open");
    if (scrim) scrim.classList.remove("visible");
  }
  if (menuButton) {
    menuButton.addEventListener("click", function () {
      sidebar.classList.toggle("sidebar-open");
      scrim.classList.toggle("visible");
    });
  }
  if (scrim) scrim.addEventListener("click", closeSidebar);
  if (sidebar) sidebar.querySelectorAll(".nav-link").forEach(function (link) {
    link.addEventListener("click", closeSidebar);
  });

  var settingsTrigger = document.getElementById("settings-trigger");
  var settingsModal = document.getElementById("settings-modal");
  if (settingsTrigger && settingsModal && settingsModal.showModal) {
    settingsTrigger.addEventListener("click", function () { settingsModal.showModal(); });
    settingsModal.addEventListener("click", function (event) {
      if (event.target === settingsModal) settingsModal.close();
    });
  }

  var themeButton = document.getElementById("theme-toggle");
  if (themeButton) {
    themeButton.addEventListener("click", function () {
      root.dataset.theme = root.dataset.theme === "light" ? "dark" : "light";
      themeButton.setAttribute(
        "aria-label",
        root.dataset.theme === "light" ? "Switch to dark theme" : "Switch to light theme"
      );
    });
  }

  document.querySelectorAll(".toast button").forEach(function (button) {
    button.addEventListener("click", function () { button.closest(".toast").remove(); });
  });
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  var fileInput = document.getElementById("file");
  if (fileInput) {
    fileInput.addEventListener("change", function () {
      var file = fileInput.files && fileInput.files[0];
      var label = document.getElementById("upload-name");
      if (file && label) label.textContent = file.name;
    });
  }
  var generatorForm = document.getElementById("generator-form");
  if (generatorForm) {
    var stages = [
      "Analyzing requirements...",
      "Generating intelligent test scenarios...",
      "Optimizing test cases...",
      "Generation complete ✓"
    ];
    generatorForm.addEventListener("submit", function (event) {
      event.preventDefault();
      var progress = document.getElementById("generation-progress");
      var message = document.getElementById("generation-message");
      var button = document.getElementById("generate-button");
      progress.hidden = false;
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
      stages.forEach(function (stage, index) {
        window.setTimeout(function () { message.textContent = stage; }, index * 480);
      });
      window.setTimeout(function () {
        HTMLFormElement.prototype.submit.call(generatorForm);
      }, stages.length * 480);
    });
    generatorForm.addEventListener("reset", function () {
      var label = document.getElementById("upload-name");
      var progress = document.getElementById("generation-progress");
      var button = document.getElementById("generate-button");
      if (label) label.textContent = "Attach a requirements file";
      if (progress) progress.hidden = true;
      if (button) {
        button.disabled = false;
        button.removeAttribute("aria-busy");
      }
      if (search) {
        search.value = "";
        filterPage("");
      }
    });
  }

  document.querySelectorAll("[data-print]").forEach(function (button) {
    button.addEventListener("click", function () { window.print(); });
  });

  document.querySelectorAll(".metric-value[data-count]").forEach(function (element) {
    var target = Number(element.dataset.count);
    if (!Number.isFinite(target) || target <= 0) return;
    var duration = 420;
    var start = performance.now();
    function tick(now) {
      var progress = Math.min(1, (now - start) / duration);
      element.textContent = String(Math.round(target * (1 - Math.pow(1 - progress, 3))));
      if (progress < 1) window.requestAnimationFrame(tick);
    }
    window.requestAnimationFrame(tick);
  });

  var runForm = document.getElementById("run-form");
  if (runForm) {
    var checkboxes = Array.prototype.slice.call(
      runForm.querySelectorAll('input[name="case_ids"]')
    );
    var selectionCount = document.getElementById("selected-count");
    function updateSelectionCount() {
      var selected = checkboxes.filter(function (checkbox) { return checkbox.checked; }).length;
      selectionCount.textContent = selected + (selected === 1 ? " selected" : " selected");
    }
    checkboxes.forEach(function (checkbox) {
      checkbox.addEventListener("change", updateSelectionCount);
    });
    runForm.querySelectorAll("[data-run-all]").forEach(function (button) {
      button.addEventListener("click", function () {
        checkboxes.forEach(function (checkbox) {
          checkbox.checked = checkbox.dataset.executable === "true";
        });
        updateSelectionCount();
      });
    });
    runForm.addEventListener("submit", function () {
      var submitter = document.activeElement;
      if (submitter && submitter.tagName === "BUTTON") {
        submitter.disabled = true;
        submitter.textContent = "Running PyTest...";
      }
    });
    updateSelectionCount();
  }

  function readJson(id) {
    var element = document.getElementById(id);
    if (!element) return null;
    try {
      return JSON.parse(element.textContent);
    } catch (error) {
      console.error("Could not read chart data:", error);
      return null;
    }
  }

  function setupCanvas(canvas, height) {
    var width = Math.max(1, Math.floor(canvas.getBoundingClientRect().width));
    var ratio = window.devicePixelRatio || 1;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    var context = canvas.getContext("2d");
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    return { context: context, width: width, height: height };
  }

  function drawLineChart(canvas, rows, range) {
    var chart = setupCanvas(canvas, 185);
    var context = chart.context;
    var width = chart.width;
    var height = chart.height;
    var end = new Date();
    end.setHours(0, 0, 0, 0);
    var start = new Date(end);
    start.setDate(start.getDate() - range + 1);
    var byDay = {};
    rows.forEach(function (row) { byDay[row.day] = row; });
    var data = [];
    for (var index = 0; index < range; index += 1) {
      var day = new Date(start);
      day.setDate(start.getDate() + index);
      var key = day.getFullYear() + "-" + String(day.getMonth() + 1).padStart(2, "0") +
        "-" + String(day.getDate()).padStart(2, "0");
      var row = byDay[key] || {};
      data.push({
        label: key.slice(5),
        executed: Number(row.executed || row.total || 0),
        passed: Number(row.passed || 0),
        failed: Number(row.failed || 0)
      });
    }
    var padding = { left: 29, right: 12, top: 10, bottom: 25 };
    var plotWidth = width - padding.left - padding.right;
    var plotHeight = height - padding.top - padding.bottom;
    var max = Math.max.apply(null, data.map(function (row) { return row.executed; }).concat([1]));
    context.font = "1";
    context.textAlign = "right";
    for (var line = 0; line <= 3; line += 1) {
      var y = padding.top + plotHeight - (line / 3) * plotHeight;
      context.beginPath();
      context.moveTo(padding.left, y);
      context.lineTo(width - padding.right, y);
      context.strokeStyle = "rgba(151, 166, 196, .11)";
      context.stroke();
      context.fillStyle = "#68758d";
      context.fillText(String(Math.round(max * line / 3)), padding.left - 7, y + 3);
    }
    var series = [
      { key: "executed", color: "#8194ff" },
      { key: "passed", color: "#39d6a0" },
      { key: "failed", color: "#ff7189" }
    ];
    series.forEach(function (item) {
      var points = data.map(function (row, index) {
        return {
          x: padding.left + (data.length === 1 ? .5 : index / (data.length - 1)) * plotWidth,
          y: padding.top + plotHeight - (row[item.key] / max) * plotHeight
        };
      });
      if (item.key === "executed" && points.length) {
        var fill = context.createLinearGradient(0, padding.top, 0, height - padding.bottom);
        fill.addColorStop(0, "rgba(116, 137, 255, .17)");
        fill.addColorStop(1, "rgba(116, 137, 255, 0)");
        context.beginPath();
        context.moveTo(points[0].x, padding.top + plotHeight);
        points.forEach(function (point) { context.lineTo(point.x, point.y); });
        context.lineTo(points[points.length - 1].x, padding.top + plotHeight);
        context.closePath();
        context.fillStyle = fill;
        context.fill();
      }
      context.beginPath();
      points.forEach(function (point, index) {
        if (index === 0) context.moveTo(point.x, point.y);
        else context.lineTo(point.x, point.y);
      });
      context.strokeStyle = item.color;
      context.lineWidth = item.key === "executed" ? 2 : 1.6;
      context.lineJoin = "round";
      context.stroke();
    });
    var labelStep = range <= 7 ? 1 : range <= 30 ? 6 : 15;
    context.fillStyle = "#68758d";
    context.textAlign = "center";
    data.forEach(function (row, index) {
      if (index % labelStep !== 0 && index !== data.length - 1) return;
      var x = padding.left + (data.length === 1 ? .5 : index / (data.length - 1)) * plotWidth;
      context.fillText(row.label, x, height - 7);
    });
  }

  function renderActivityChart() {
    var canvas = document.getElementById("activity-chart");
    var data = readJson("activity-data");
    if (!canvas || !data) return;
    var active = document.querySelector(".chart-filter button.active");
    drawLineChart(canvas, data, active ? Number(active.dataset.range) : 7);
  }
  document.querySelectorAll(".chart-filter button").forEach(function (button) {
    button.addEventListener("click", function () {
      document.querySelectorAll(".chart-filter button").forEach(function (item) {
        item.classList.toggle("active", item === button);
      });
      renderActivityChart();
    });
  });
  renderActivityChart();

  function drawDonut(canvas, values, colors, centerValue, centerLabel) {
    var chart = setupCanvas(canvas, canvas.clientWidth);
    var context = chart.context;
    var size = Math.min(chart.width, chart.height);
    var centerX = chart.width / 2;
    var centerY = chart.height / 2;
    var radius = size * .37;
    var total = values.reduce(function (sum, value) { return sum + value; }, 0);
    context.beginPath();
    context.arc(centerX, centerY, radius, 0, Math.PI * 2);
    context.strokeStyle = "rgba(140, 155, 185, .12)";
    context.lineWidth = Math.max(12, size * .12);
    context.stroke();
    if (total) {
      var angle = -Math.PI / 2;
      values.forEach(function (value, index) {
        if (!value) return;
        var next = angle + value / total * Math.PI * 2;
        context.beginPath();
        context.arc(centerX, centerY, radius, angle, next);
        context.strokeStyle = colors[index];
        context.lineWidth = Math.max(12, size * .12);
        context.lineCap = "butt";
        context.stroke();
        angle = next;
      });
    }
    context.textAlign = "center";
    context.textBaseline = "middle";
    context.fillStyle = "#edf2ff";
    context.font = "7";
    context.fillText(String(centerValue), centerX, centerY - 5);
    context.fillStyle = "#748199";
    context.font = "1";
    context.fillText(centerLabel, centerX, centerY + 11);
  }

  var riskCanvas = document.getElementById("risk-chart");
  var riskData = readJson("risk-data");
  if (riskCanvas && riskData) {
    drawDonut(riskCanvas, [riskData.High || 0, riskData.Medium || 0, riskData.Low || 0],
      ["#ff7189", "#ffbf69", "#39d6a0"],
      (riskData.High || 0) + (riskData.Medium || 0) + (riskData.Low || 0), "defects");
  }

  var reportData = readJson("report-data");
  var outcomeCanvas = document.getElementById("report-outcome");
  if (outcomeCanvas && reportData) {
    drawDonut(outcomeCanvas, reportData.values || [], ["#39d6a0", "#ff7189", "#ffbf69"],
      (reportData.values || []).reduce(function (sum, value) { return sum + value; }, 0), "results");
  }
  var trendCanvas = document.getElementById("report-trend");
  if (trendCanvas && reportData) {
    drawLineChart(trendCanvas, (reportData.run_labels || []).map(function (day, index) {
      return {
        day: day,
        total: reportData.run_values[index],
        passed: reportData.run_passed[index],
        failed: reportData.run_failed[index]
      };
    }), 90);
  }
  document.querySelectorAll(".risk-bars i").forEach(function (bar) {
    var value = Number(bar.dataset.value || 0);
    var bars = Array.prototype.slice.call(document.querySelectorAll(".risk-bars i"));
    var total = bars.reduce(function (sum, item) { return sum + Number(item.dataset.value || 0); }, 0);
    bar.style.setProperty("--bar-width", (total ? value / total * 100 : 0) + "%");
  });

  function renderModuleChart() {
    var moduleCanvas = document.getElementById("module-chart");
    if (!moduleCanvas || !reportData) return;
    var moduleChart = setupCanvas(moduleCanvas, 177);
    var context = moduleChart.context;
    var labels = reportData.module_labels || [];
    var values = reportData.module_values || [];
    var left = 120, right = 33, top = 7, rowHeight = labels.length ? 23 : 28;
    var width = moduleChart.width;
    context.font = "1";
    labels.forEach(function (label, index) {
      var y = top + index * rowHeight;
      context.fillStyle = "#8996ad";
      context.textAlign = "right";
      context.fillText(label.length > 19 ? label.slice(0, 18) + "…" : label, left - 9, y + 10);
      context.fillStyle = "rgba(140,155,185,.1)";
      context.fillRect(left, y + 2, Math.max(20, width - left - right), 7);
      var barWidth = Math.max(20, width - left - right) * Math.max(0, Math.min(100, values[index])) / 100;
      context.fillStyle = values[index] > 0 ? "#ff7189" : "#65748e";
      context.fillRect(left, y + 2, barWidth, 7);
      context.textAlign = "left";
      context.fillStyle = "#aebbd0";
      context.fillText(values[index] + "%", width - right + 7, y + 10);
    });
    if (!labels.length) {
      context.fillStyle = "#78859d";
      context.textAlign = "center";
      context.fillText("No module results available", width / 2, 80);
    }
  }
  renderModuleChart();

  window.addEventListener("resize", function () {
    renderActivityChart();
    if (riskCanvas && riskData) {
      drawDonut(riskCanvas, [riskData.High || 0, riskData.Medium || 0, riskData.Low || 0],
        ["#ff7189", "#ffbf69", "#39d6a0"],
        (riskData.High || 0) + (riskData.Medium || 0) + (riskData.Low || 0), "defects");
    }
    if (outcomeCanvas && reportData) {
      drawDonut(outcomeCanvas, reportData.values || [], ["#39d6a0", "#ff7189", "#ffbf69"],
        (reportData.values || []).reduce(function (sum, value) { return sum + value; }, 0), "results");
    }
    if (trendCanvas && reportData) {
      drawLineChart(trendCanvas, (reportData.run_labels || []).map(function (day, index) {
        return { day: day, total: reportData.run_values[index], passed: reportData.run_passed[index],
          failed: reportData.run_failed[index] };
      }), 90);
    }
    renderModuleChart();
  });
}());
