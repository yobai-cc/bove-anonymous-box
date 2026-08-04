// 内容字数计数与轻量校验
document.addEventListener("DOMContentLoaded", function () {
  const ta = document.querySelector("[data-maxlength]");
  if (!ta) return;
  const max = parseInt(ta.getAttribute("data-maxlength"), 10);
  const counter = document.querySelector("[data-charcounter]");
  const update = function () {
    const len = ta.value.length;
    if (counter) {
      counter.textContent = len + " / " + max;
      counter.style.color = len > max ? "#c0392b" : len < 10 ? "#c8851a" : "#6b7785";
    }
  };
  ta.addEventListener("input", update);
  update();
});
