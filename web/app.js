(async function () {
  const resp = await fetch("../output/routes.json");
  if (!resp.ok) {
    document.getElementById("warnings").innerHTML =
      "<p style='color:red'>Failed to load routes.json — run <code>python3 prototype.py</code> first.</p>";
    return;
  }
  const data = await resp.json();

  const map = L.map("map").setView([data.depot.lat, data.depot.lon], 12);

  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "&copy; OpenStreetMap contributors",
    maxZoom: 19,
  }).addTo(map);

  const depotIcon = L.divIcon({
    html: "<div style='background:#1d3557;color:#fff;width:24px;height:24px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:14px;font-weight:bold;border:3px solid #000'>D</div>",
    iconSize: [24, 24],
    iconAnchor: [12, 12],
  });
  L.marker([data.depot.lat, data.depot.lon], { icon: depotIcon })
    .bindPopup("<b>" + data.depot.name + "</b><br>Suburban warehouse — vehicles start and end here")
    .addTo(map);

  const allMarkers = [];
  const vehicleLayerGroups = {};

  data.vehicles.forEach((v) => {
    const layerGroup = L.layerGroup().addTo(map);

    const polyline = L.polyline(v.polyline, {
      color: v.color,
      weight: 4,
      opacity: 0.8,
    }).addTo(layerGroup);
    allMarkers.push(polyline);

    v.stops.forEach((stop) => {
      let marker;
      if (stop.refrigerated) {
        marker = L.marker([stop.lat, stop.lon], {
          icon: L.divIcon({
            html: "<div style='background:" + v.color + ";color:#fff;width:22px;height:22px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:11px;border:2px solid #000'>❄</div>",
            iconSize: [22, 22],
            iconAnchor: [11, 11],
          }),
        });
      } else if (stop.priority === "critical") {
        marker = L.circleMarker([stop.lat, stop.lon], {
          radius: 9,
          color: "#000",
          weight: 3,
          fillColor: v.color,
          fillOpacity: 0.9,
        });
      } else {
        marker = L.circleMarker([stop.lat, stop.lon], {
          radius: 6,
          color: v.color,
          weight: 2,
          fillColor: v.color,
          fillOpacity: 0.7,
        });
      }
      marker.bindPopup(
        "<b>" + stop.client_name + "</b><br>" +
        stop.client_type + " | " + stop.priority +
        (stop.refrigerated ? " | ❄ refrigerated" : "") +
        "<br>Vehicle: " + v.vehicle_id + " | Driver: " + v.driver_name +
        "<br>Arrival: " + stop.arrival_time + " | Depart: " + stop.depart_time
      );
      marker.addTo(layerGroup);
      allMarkers.push(marker);
    });

    vehicleLayerGroups[v.vehicle_id] = layerGroup;
  });

  data.unassigned.forEach((u) => {
    const marker = L.marker([u.lat, u.lon], {
      icon: L.divIcon({
        html: "<div style='background:#888;color:#fff;width:22px;height:22px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:14px;font-weight:bold'>?</div>",
        iconSize: [22, 22],
        iconAnchor: [11, 11],
      }),
    }).bindPopup(
      "<b>" + u.client_name + "</b><br>Unassigned<br>" +
      "Zone: " + u.zone + "<br>" +
      "Reason: " + u.reason
    );
    marker.addTo(map);
    allMarkers.push(marker);
  });

  if (allMarkers.length > 0) {
    const group = L.featureGroup(allMarkers);
    map.fitBounds(group.getBounds().pad(0.1));
  }

  const vehicleList = document.getElementById("vehicle-list");
  data.vehicles.forEach((v) => {
    const h = Math.floor(v.total_minutes / 60);
    const m = v.total_minutes % 60;
    const row = document.createElement("div");
    row.className = "vehicle-row";
    const checked = "checked";
    row.innerHTML =
      "<input type='checkbox' " + checked + " class='vehicle-toggle' data-vehicle='" + v.vehicle_id + "'>" +
      "<span class='vehicle-swatch' style='background:" + v.color + "'></span>" +
      "<div class='vehicle-info'>" +
      "<strong>" + v.vehicle_id + " " + v.vehicle_type + "</strong> &mdash; " + v.driver_name +
      "<br><span class='vehicle-stats'>" + v.stops.length + " stops | " + h + "h" + (m < 10 ? "0" : "") + m + " | " +
      (v.refrigerated ? "❄ " : "") + "</span>" +
      "</div>";
    vehicleList.appendChild(row);
  });

  document.getElementById("vehicle-list").addEventListener("change", function (e) {
    if (e.target.classList.contains("vehicle-toggle")) {
      const vid = e.target.dataset.vehicle;
      const lg = vehicleLayerGroups[vid];
      if (!lg) return;
      if (e.target.checked) {
        map.addLayer(lg);
      } else {
        map.removeLayer(lg);
      }
    }
  });

  const warningsSection = document.getElementById("warnings");
  if (data.warnings.length > 0) {
    let html = "<h2>Warnings (" + data.warnings.length + ")</h2><ul class='warning-list'>";
    data.warnings.forEach(function (w) {
      html += "<li class='warning'>" + w + "</li>";
    });
    html += "</ul>";
    warningsSection.innerHTML += html;
  } else {
    warningsSection.innerHTML += "<h2>Warnings</h2><p style='color:#666'>(none)</p>";
  }

  warningsSection.innerHTML +=
    "<div class='legend'>" +
    "<b>Legend:</b> &bullet; critical = bold black ring | ❄ = refrigerated | D = depot | ? = unassigned" +
    "</div>";
})();
