/* Small motion helpers: count-up numbers and button ripples. */
(function () {
    var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    // Count-up for the numbers in coloured stat tiles
    if (!reduce) {
        document.querySelectorAll(".stat .value").forEach(function (el) {
            if (el.children.length) return;

            var text = el.textContent.trim();
            var m = text.match(/^([^\d-]*)([\d,]+(?:\.\d+)?)(.*)$/);
            if (!m) return;

            var target = parseFloat(m[2].replace(/,/g, ""));
            if (!isFinite(target) || target === 0) return;

            var decimals = (m[2].split(".")[1] || "").length;
            var start = performance.now();
            var duration = 1300;

            function tick(now) {
                var p = Math.min((now - start) / duration, 1);
                var eased = 1 - Math.pow(1 - p, 4);
                el.textContent = m[1] + (target * eased).toLocaleString("en-IN", {
                    minimumFractionDigits: decimals,
                    maximumFractionDigits: decimals
                }) + m[3];
                if (p < 1) { requestAnimationFrame(tick); } else { el.textContent = text; }
            }

            requestAnimationFrame(tick);
        });
    }

    // Ripple on buttons
    document.addEventListener("click", function (e) {
        var btn = e.target.closest(".btn");
        if (!btn || reduce) return;

        var rect = btn.getBoundingClientRect();
        var size = Math.max(rect.width, rect.height);
        var dot = document.createElement("span");
        dot.className = "ripple";
        dot.style.width = dot.style.height = size + "px";
        dot.style.left = (e.clientX - rect.left - size / 2) + "px";
        dot.style.top = (e.clientY - rect.top - size / 2) + "px";
        btn.appendChild(dot);
        setTimeout(function () { dot.remove(); }, 700);
    });
})();
