(function () {
  "use strict";
  // Each saved vertex carries cumulative metres from the trip origin.
  function streetPosition(path, progress) {
    const metres = path[path.length - 1][2] * Math.min(1, Math.max(0, progress || 0));
    let lo = 0, hi = path.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >>> 1;
      if (path[mid][2] < metres) lo = mid + 1;
      else hi = mid;
    }
    const b = path[lo], a = path[Math.max(0, lo - 1)];
    const fraction = b[2] > a[2] ? (metres - a[2]) / (b[2] - a[2]) : 0;
    return [a[0] + fraction * (b[0] - a[0]), a[1] + fraction * (b[1] - a[1])];
  }

  function grid([lng, lat], projection) {
    return {
      grid_x: (lng - projection.lng) / projection.lng_per_grid,
      grid_y: (lat - projection.lat) / projection.lat_per_grid,
    };
  }

  function clock(frame) {
    if (!frame || !/^\d{1,2}:\d{2}$/.test(frame.time || '')) return NaN;
    const [h, m] = frame.time.split(':').map(Number);
    return Number(frame.day) * 1440 + h * 60 + m;
  }

  function progressAt(travel, frame, next, fraction) {
    const minutes = clock(next) - clock(frame);
    if (!Number.isFinite(minutes) || minutes <= 0 || !travel.minutes) return travel.progress;
    return Math.min(1, travel.progress + Math.max(0, Math.min(1, fraction)) * minutes / travel.minutes);
  }
  window.GAStreet = {position: streetPosition, grid, progressAt};
})();
