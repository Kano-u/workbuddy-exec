/* WorkBuddy 云端 Homepage 交互增强：动态问候、搜索提示、工具栏提示 */
(function () {
  if (window.__wbHomepageEnhanced) return;
  window.__wbHomepageEnhanced = true;

  function setText(el, text) {
    if (el && el.textContent !== text) el.textContent = text;
  }

  function enhance() {
    var greeting = document.querySelector(".information-widget-greeting span");
    if (greeting) {
      var h = new Date().getHours();
      var period = h < 5 ? "夜深了" : h < 11 ? "早上好" : h < 13 ? "中午好" : h < 18 ? "下午好" : "晚上好";
      setText(greeting, period + "，欢迎回来 👋");
    }

    var search = document.querySelector(".information-widget-search input");
    if (search && !search.dataset.wbEnhanced) {
      search.dataset.wbEnhanced = "1";
      search.placeholder = "搜索服务 / 网址…";
      search.title = "直接键入任意字符即可唤出快捷启动；Esc 关闭";
    }

    var quick = document.querySelector('dialog input[placeholder="Search"]');
    if (quick && !quick.dataset.wbEnhanced) {
      quick.dataset.wbEnhanced = "1";
      quick.placeholder = "搜索服务 / 书签 / 网址 / 网页…";
    }

    var theme = document.querySelector("#theme");
    if (theme && !theme.dataset.wbEnhanced) {
      theme.dataset.wbEnhanced = "1";
      theme.title = "切换浅色 / 深色主题";
      theme.style.cursor = "pointer";
      theme.addEventListener("click", function (e) {
        if (e.target && e.target.closest && e.target.closest("svg.cursor-pointer")) return;
        var toggle = theme.querySelector("svg.cursor-pointer");
        if (toggle) toggle.dispatchEvent(new MouseEvent("click", { bubbles: true }));
      });
    }

    var color = document.querySelector("#color");
    if (color && !color.dataset.wbEnhanced) {
      color.dataset.wbEnhanced = "1";
      var btn = color.querySelector("button");
      if (btn) btn.title = "切换主题配色（22 种）";
    }

    var reval = document.querySelector("#revalidate");
    if (reval && !reval.dataset.wbEnhanced) {
      reval.dataset.wbEnhanced = "1";
      reval.title = "重新加载配置并刷新";
      reval.style.cursor = "pointer";
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", enhance);
  } else {
    enhance();
  }
  setInterval(enhance, 1500);
})();
