/* Illustrative scenes only. Coordinates are in an 800 × 530 drawing space.
   The street and skyline layers are cached separately so that traffic passes
   behind buildings without rebuilding the geometry on every frame. */
function createCityScene(screen) {
  "use strict";
  const tau = Math.PI * 2;
  const project = (x, z, h = 0) => [400 + (x - z) * 12, 112 + (x + z) * 6 - h];
  let ctx = screen;

  function polygon(points, fill, stroke, width = 1) {
    ctx.beginPath();
    points.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
    if (fill) {
      ctx.closePath();
      ctx.fillStyle = fill;
      ctx.fill();
    }
    if (stroke) {
      ctx.strokeStyle = stroke;
      ctx.lineWidth = width;
      ctx.stroke();
    }
  }

  function oval(x, y, rx, ry, fill) {
    ctx.beginPath();
    ctx.ellipse(x, y, rx, ry, 0, 0, tau);
    ctx.fillStyle = fill;
    ctx.fill();
  }

  function tile(x, z, w, d, h, color) {
    polygon([project(x, z, h), project(x + w, z, h),
      project(x + w, z + d, h), project(x, z + d, h)], color);
  }

  function block(x, z, w, d, base, top, roof, left, right) {
    const a = project(x, z + d, base);
    const b = project(x + w, z + d, base);
    const c = project(x + w, z, base);
    const rise = ([u, v]) => [u, v - top + base];
    polygon([a, b, rise(b), rise(a)], left);
    polygon([b, c, rise(c), rise(b)], right);
    tile(x, z, w, d, top, roof);
  }

  const avenues = [7, 15, 23];
  function streets() {
    ctx.shadowColor = "#145b493e";
    ctx.shadowBlur = 50;
    ctx.shadowOffsetY = 25;
    tile(0, 0, 30, 30, -14, "#79aa94");
    ctx.shadowColor = "transparent";
    ctx.shadowOffsetY = ctx.shadowBlur = 0;
    block(0, 0, 30, 30, -17, -4, "#def2d6", "#b7d5c3", "#82ad99");
    block(0, 0, 30, 30, -5, 0, "#eeeede", "#f9f7e9", "#cdd8c3");
    // A canal, paths on the embankments, and three bridges.
    const water = ctx.createLinearGradient(600, 200, 300, 400);
    water.addColorStop(0, "#59bdb2");
    water.addColorStop(1, "#84d6d4");
    tile(18, 0, 4.5, 30, 0, water);
    tile(18, 0, .6, 30, 0, "#287b7859");
    tile(18, 0, .21, 30, 1, "#9aa996");
    tile(22.28, 0, .22, 30, 1, "#fefbed");
    for (let i = 0; i < 80; i++) {
      tile(18.4 + (i * 1.33) % 3.5, (i * 4.777) % 29.3, .075, .3 + (i % 5) * .15, 0, "#ebffff85");
    }
    for (const z of avenues) {
      block(17.7, z - 1.3, 5.1, 2.6, -6, 1, "#fffdf1", "#789e94", "#57736f");
      tile(17.9, z + 1.3, 4.6, .75, 0, "#135c6050");
      tile(0, z - .92, 30, 1.84, 1, "#aab8af");
      for (let i = .4; i < 30; i += 1.25) tile(i, z, .67, .065, 1, "#fffce6");
    }
    tile(7, 0, 2, 30, 1, "#aab8af");
    for (let i = .4; i < 30; i += 1.25) tile(8, i, .065, .65, 1, "#fffce6");
    for (const z of avenues) {
      for (let i = 0; i < 6; i++) {
        for (const x of [6.35, 9.2]) tile(x, z - .8 + i * .29, .47, .15, 1, "#fffef1");
        for (const side of [-1.6, 1.15]) tile(7.17 + i * .3, z + side, .15, .47, 1, "#fffef1");
      }
    }
    for (const [x, w] of [[.3, 6.1], [9.5, 7.8], [23, 6.6]]) {
      for (const [z, d] of [[.3, 5.25], [8.5, 5], [16.5, 5], [24.4, 5.2]]) {
        tile(x, z, w, d, 0, "#b6d594");
        tile(x + .25, z + .25, w - .5, d - .5, 0, "#c9df9f");
      }
    }
    tile(12.5, 16.5, .75, 5, 0, "#faf3d6");
    tile(9.4, 18.6, 8.3, .75, 0, "#faf3d6");
    tile(23, 24, 3.6, 5.7, 0, "#95ca94");
    const [cx, cy] = project(12.9, 19);
    oval(cx, cy, 29, 14, "#f7edcb");
    oval(cx, cy, 21, 10, "#78bdaf");
    oval(cx, cy - 1, 17, 8, "#a3e2d5");
    oval(cx, cy - 2, 8, 4, "#f9fecb");
    oval(cx, cy - 7, 2, 8, "#fffdf1");
  }

  // Facades are local rectangles skewed onto the two visible sides.
  function facade(x, y, width, height, side, glass, light) {
    ctx.save();
    ctx.transform(side, -.5, 0, 1, x, y);
    const cols = Math.max(2, Math.round(width / 8));
    const step = (width - 5) / cols;
    for (let floor = 5; floor < height - 7; floor += 10) {
      if (glass) {
        ctx.fillStyle = side < 0 ? "#80b9b3" : "#398a86";
        ctx.fillRect(1, floor, width - 2, 7.8);
        ctx.fillStyle = "#dffcf878";
        for (let k = 3; k < width; k += 6) ctx.fillRect(k, floor, 1, 7);
      } else {
        for (let k = 0; k < cols; k++) {
          ctx.fillStyle = (floor + k * 9) % 17 === 0 ? "#ffcb73" : light;
          ctx.fillRect(3 + k * step, floor, step * .64, 5.6);
        }
      }
    }
    ctx.fillStyle = side < 0 ? "#527e78" : "#315b57";
    ctx.fillRect(width / 2 - 3.5, height - 8, 7, 8);
    ctx.restore();
  }

  function building(x, z, w, d, h, style) {
    const house = style === "house";
    const glass = style === "glass";
    const warm = house || style === "brick";
    const left = warm ? "#ffe1b6" : glass ? "#c9e9db" : "#fffdf1";
    const right = warm ? "#dea47c" : glass ? "#73b3aa" : "#c3d8cb";
    tile(x + .8, z + .16, w + .3, d + .25, 0, "#123c3640");
    block(x, z, w, d, 0, h, "#fffdef", left, right);
    const [u, v] = project(x + w, z + d, h);
    facade(u, v, w * 12, h, -1, glass, "#75a5a2");
    facade(u, v, d * 12, h, 1, glass, "#477e7c");
    if (house) {
      const peak = h + 12;
      const front = project(x + w / 2, z + d, peak);
      const back = project(x + w / 2, z, peak);
      polygon([project(x, z + d, h), front, [u, v]], left);
      polygon([project(x - .15, z, h), back, front, project(x - .15, z + d, h)], "#ffab65");
      polygon([back, project(x + w + .15, z, h), [u + 2, v], front], "#da6843");
      oval(u - w * 6, v - w * 3 - 3, 1.8, 2, "#9e613c");
    } else {
      block(x - .08, z - .08, w + .16, d + .16, h, h + 3, "#fffef5", "#e4efdf", "#9cbeb1");
      tile(x + .22, z + .22, w - .44, d - .44, h + 3, style === "garden" ? "#8ebc73" : "#d4e1cf");
      block(x + .48, z + .44, w * .4, d * .4, h + 3, h + 8, "#fffef2", "#edf1df", "#acc1b1");
      if (h > 100) {
        const [a, b] = project(x + 1, z + 1, h + 7);
        polygon([[a, b], [a, b - 16]], null, "#419384", 1.8);
        oval(a, b - 16, 2, 2, "#ed9755");
      }
    }
  }

  function tree(x, z, size, variant) {
    const [a, b] = project(x, z);
    const colors = [
      ["#36805d", "#63ab71", "#96ca76"],
      ["#508f5f", "#8fbd63", "#bcd97e"],
      ["#146b5f", "#268d6c", "#59b17a"],
      ["#c57c31", "#efa949", "#ffcd6b"],
    ][variant];
    oval(a + size * .56, b, size * 1.12, size * .44, "#194d3938");
    ctx.fillStyle = "#795d41";
    ctx.fillRect(a - 1.3, b - size * 1.4, 2.6, size * 1.5);
    const y = b - size * 1.6;
    oval(a, y, size, size * 1.25, colors[0]);
    oval(a - size * .18, y - size * .25, size * .83, size, colors[1]);
    oval(a - size * .36, y - size * .65, size * .53, size * .6, colors[2]);
  }

  function skyline() {
    const objects = [];
    const add = (order, draw) => objects.push({ order, draw });
    const lots = [
      [1, 1, 3, 3.8, 48], [4.6, 1, 1.7, 3.6, 74, "glass"],
      [10, .8, 3, 3.7, 84, "garden"], [13.7, 1.8, 3, 3.3, 53],
      [1, 9, 2.3, 3.5, 35, "brick"], [4, 8.8, 2.5, 3.8, 77],
      [10, 8.8, 3.6, 3.6, 132, "glass"], [14.2, 9.6, 2.6, 3.2, 66, "garden"],
      [1, 17, 2, 3.4, 32, "house"], [4, 17, 2.2, 3.7, 48, "garden"],
      [1.7, 25, 2.2, 3.7, 20, "house"], [4.6, 25, 1.8, 2.6, 24, "house"],
      [10, 25, 4, 3.8, 33, "brick"], [14.6, 24.8, 2.2, 3.4, 24, "house"],
      [23.6, .9, 3, 3.9, 76, "glass"], [27.2, 1.7, 2, 3.3, 33],
      [23.7, 9, 2.2, 3.3, 39], [26.7, 9.3, 2.5, 3.6, 53, "brick"],
      [23.8, 17.3, 2.1, 3.6, 22, "house"], [26.7, 17, 2.3, 3.6, 26, "house"],
      [26.9, 24.9, 2.1, 3.6, 19, "house"],
    ];
    for (const lot of lots) {
      const [x, z, w, d] = lot;
      add(x + z + w + d, () => building(...lot));
    }
    let seed = 0;
    function plant(x, z, size) {
      const index = seed++;
      add(x + z, () => tree(x, z, size + (index * 7) % 4, index % 13 ? index % 3 : 3));
    }
    for (const z of [5.6, 13.4, 21.4, 29.25]) {
      for (const x of [.9, 2, 4.2, 6.3, 10, 11.2, 14.3, 16.9, 23.4, 25.7, 28.7]) {
        plant(x, z, (x === 6.3 || x === 10) ? 5 : 8);
      }
    }
    for (const z of [.7, 2.6, 4.4, 8.6, 10.3, 12, 16.8, 18, 20.4, 24.7, 27.3]) {
      plant(17.4, z, 5);
      plant(22.9, z + .4, 5);
    }
    for (const [x, z] of [[10, 17.7], [11.3, 17], [14, 17], [15.5, 17.4], [16, 20], [10.5, 20],
      [23.8, 25.1], [24.9, 25.4], [25.6, 26.4], [24, 27.8], [26.5, 28.6]]) plant(x, z, 10);
    // Pedestrians on the walkways, at the square and on the waterfront.
    for (let i = 0; i < 36; i++) {
      const x = .7 + (i * 5.85) % 28;
      const z = avenues[i % 3] + (i % 2 ? 1.16 : -1.16);
      add(x + z, () => {
        const [a, b] = project(x, z);
        oval(a + 1, b, 3, 1.4, "#28453b47");
        ctx.fillStyle = "#193c3e";
        ctx.fillRect(a - 1, b - 5, 2, 5);
        oval(a, b - 6, 1.8, 3, ["#e96b35", "#3484a5", "#ffbc53", "#106c58"][i % 4]);
        oval(a, b - 10, 1.8, 1.8, "#594535");
      });
    }
    objects.sort((a, b) => a.order - b.order).forEach(item => item.draw());
  }

  function layer(paint) {
    const canvas = document.createElement("canvas");
    canvas.width = 1600;
    canvas.height = 1060;
    ctx = canvas.getContext("2d");
    ctx.scale(2, 2);
    ctx.lineJoin = "round";
    paint();
    ctx = screen;
    return canvas;
  }

  const ground = layer(streets);
  const buildings = layer(skyline);
  function bus(x, z) {
    const amber = "#f28832";
    block(x, z - .41, 2.8, .82, 1, 11, "#ffcf79", amber, "#a64926");
    block(x + .06, z - .41, 2.7, .82, 5, 10, "#ffe6a4", "#204958", "#143541");
    for (let n = 1; n <= 4; n++) {
      const [a, b] = project(x + n * .54, z + .41, 5);
      ctx.fillStyle = amber;
      ctx.fillRect(a - .7, b - 5, 1.4, 5);
    }
    for (const offset of [.5, 2.28]) {
      const [a, b] = project(x + offset, z + .41, 1);
      oval(a, b, 2, 2.7, "#243b40");
      oval(a, b, .8, 1.3, "#d8e1d4");
    }
  }

  function city(time, service = "regular") {
    ctx.drawImage(ground, 0, 0, 800, 530);
    const paint = ["#ec794a", "#fffce6", "#ffc04d", "#238e82"];
    for (let i = 0; i < 14; i++) {
      if (i === 1) {
        if (service === "regular") {
          const x = (19 + time * 1.4) % 33;
          if (x < 27.2) bus(x, 15.45);
        } else if (service === "extra") {
          // Both maps show 07:10. Only B has a bus on the bridge.
          const [u, v] = project(20, 15.45);
          oval(u, v, 60, 29, "#ff982778");
          bus(18.6, 15.45);
        }
        continue;
      }
      const vertical = i >= 10;
      const longVehicle = i % 5 === 0;
      const length = longVehicle ? 2.25 : 1.18;
      const h = longVehicle ? 8 : 5;
      const lane = (vertical ? 8 : avenues[i % 3]) + (i % 2 ? .45 : -.45);
      const t = (time * (1.1 + (i % 3) * .19) + i * 8.37 + 3) % (30 + length);
      const p = i % 2 ? t - length : 30 - t;
      if (p < 0 || p + length > 30) continue;
      const x = vertical ? lane - .3 : p;
      const z = vertical ? p : lane - .3;
      const w = vertical ? .6 : length;
      const d = vertical ? length : .6;
      block(x, z, w, d, 1, h, paint[i % 4], paint[i % 4], "#425e57");
      block(x + .09, z + .09, w - .18, d - .18, h - 2.6, h + 1, paint[i % 4], "#375962", "#214853");
    }
    ctx.drawImage(buildings, 0, 0, 800, 530);
  }

  // The same four residents appear at home and in the network view.
  function portrait(id) {
    const hair = ["#302c2d", "#213a43", "#55362a", "#686e6b"][id];
    const skin = ["#ffcc9b", "#eca272", "#ffbc86", "#f3b887"][id];
    const shirt = ["#167e71", "#4269a3", "#e47736", "#405452"][id];
    oval(0, 0, 32, 32, ["#ffe5ad", "#d3e6f9", "#fcd6bb", "#d4edd5"][id]);
    if (!id) {
      oval(-2, -1, 17, 21, hair);
      oval(-11, 7, 11, 14, hair);
    }
    if (id === 2) oval(-6, -19, 9, 9, hair);
    oval(0, 33, 23, 20, shirt);
    oval(0, 15, 6, 5, "#fff8df");
    ctx.fillStyle = skin;
    ctx.fillRect(-4, 6, 8, 11);
    oval(0, -7, 15, 15, hair);
    oval(-12, 0, 3, 4, skin);
    oval(12, 0, 3, 4, skin);
    oval(0, -1, 12.7, 14, skin);
    if (id === 1 || id === 3) {
      oval(-6, -13, 10, 6, hair);
      oval(6, -14, 8, 5, hair);
    } else {
      ctx.save();
      ctx.rotate(-.6);
      oval(-2, -14, 12, 6, hair);
      ctx.restore();
      oval(10, -11, 4, 7, hair);
    }
    for (const sign of [-1, 1]) {
      oval(sign * 5, -.7, 1.2, 1.65, "#213336");
      oval(sign * 8, 4, 2.4, 1.55, "#f1836c85");
      if (id === 3 || id === 1) {
        ctx.beginPath();
        ctx.arc(sign * 5.6, -.6, 4.4, 0, tau);
        ctx.strokeStyle = "#243d3f";
        ctx.lineWidth = 1.25;
        ctx.stroke();
      }
    }
    if (id === 1 || id === 3) polygon([[-1.5, -1], [1.5, -1]], null, "#243d3f", 1.4);
    ctx.beginPath();
    ctx.arc(0, 3, 4, .22 * Math.PI, .78 * Math.PI);
    ctx.strokeStyle = "#8b4c42";
    ctx.lineWidth = 1.3;
    ctx.stroke();
  }

  function resident(id, x, y, radius) {
    ctx.save();
    ctx.translate(x, y);
    ctx.scale(radius / 32, radius / 32);
    ctx.shadowColor = "#173b3640";
    ctx.shadowBlur = 12;
    ctx.shadowOffsetY = 4;
    oval(0, 0, 36, 36, "#fff");
    ctx.shadowColor = "transparent";
    ctx.beginPath();
    ctx.arc(0, 0, 32, 0, tau);
    ctx.clip();
    portrait(id);
    ctx.restore();
  }

  // x, y, radius, street anchor. The buttons and the illustration share
  // one coordinate system so that each portrait is also a keyboard target.
  const pins = [[153, 147, 33, 289], [633, 130, 31, 211], [676, 268, 32, 330], [320, 313, 30, 366]];
  const group = [[167, 158, 44], [539, 148, 44], [641, 306, 44], [295, 402, 44]];
  const comparison = [[400, 130, 36]];
  const anchors = [pins, group, comparison];
  function daily(time, dark) {
    city(time);
    pins.forEach(([x, y, r, base], i) => {
      const ink = dark ? "#a2ffce" : "#168362";
      ctx.setLineDash([4, 4]);
      polygon([[x, y], [x, base]], null, ink, 2);
      ctx.setLineDash([]);
      oval(x, base, 10, 6, "#ffffffae");
      oval(x, base, 5, 4, "#068466");
      resident(i, x, y, r);
    });
  }

  function network(time, dark, selected) {
    const stroke = dark ? "#6fc4a7" : "#308d77";
    // Neighbours are clustered around the residents, with ties across clusters.
    group.forEach(([x, y], i) => {
      const [u, v] = group[(i + 1) % group.length];
      const linked = i === selected || (i + 1) % group.length === selected;
      polygon([[x, y], [u, v]], null, linked ? stroke : stroke + "55", linked ? 4 : 2);
      const t = (time * .17 + i * .36) % 1;
      oval(x + (u - x) * t, y + (v - y) * t, 6, 6, "#ed9051");
      for (let j = 0; j < 12; j++) {
        const angle = j * tau / 12 + i * .2 + time * .035;
        const distance = 80 + (j * 17) % 65;
        const a = x + distance * Math.cos(angle);
        const b = y + distance * Math.sin(angle) * .8;
        polygon([[x, y], [a, b]], null, stroke + "75", 1.5);
        oval(a, b, 6, 6, j % 4 ? stroke : "#ef9856");
      }
    });
    group.forEach(([x, y, r], i) => resident(i, x, y, r));
  }

  // Small location pin on the bridge, kept legible at phone widths.
  function busMarker(x, y) {
    ctx.save();
    ctx.translate(x, y);
    const orange = "#c45620";
    polygon([[-11, -18], [0, 0], [11, -18]], orange);
    oval(0, -35, 25, 25, "#fff");
    oval(0, -35, 22, 22, orange);
    ctx.fillStyle = "#fff";
    ctx.beginPath();
    ctx.roundRect(-11, -49, 22, 25, 5);
    ctx.fill();
    ctx.fillRect(-9, -25, 4, 4);
    ctx.fillRect(5, -25, 4, 4);
    ctx.fillStyle = orange;
    ctx.fillRect(-8, -44, 16, 10);
    for (const side of [-6, 6]) oval(side, -29, 2, 2, orange);
    ctx.restore();
  }

  function worlds(time, dark, selected) {
    const colors = dark ? ["#98edc5", "#ffbe8d"] : ["#097558", "#ae5328"];
    resident(selected, ...comparison[0]);
    for (const i of [0, 1]) {
      const x = i ? 591 : 209;
      ctx.setLineDash([6, 7]);
      ctx.lineDashOffset = -time * 22;
      polygon([[400, 173], [400, 185], [x, 185], [x, 212]], null, colors[i], 2.5);
      ctx.setLineDash([]);
      ctx.save();
      const scale = .46;
      ctx.translate(x - 400 * scale, 174);
      ctx.scale(scale, scale);
      city(time, i ? "extra" : "control");
      ctx.restore();
      if (i) {
        const [u, v] = project(20, 15.45, 16);
        busMarker(x + (u - 400) * scale, 174 + v * scale);
      }
    }
  }

  function draw(scene, time, dark, selected) {
    ctx.save();
    [daily, network, worlds][scene](time, dark, selected);
    ctx.restore();
  }
  return { draw, anchors };
}
