// The Browse tab's cosmetic filter engine, injected into every frame before the page's scripts
// (src/adblock.rs, init_scripts). It defines window.__ytdCosmetic:
//
// - css(text): hiding rules of the page's host, one rule at a time (a bad selector only drops itself).
// - procedural(filters): uBO's procedural filters as adblock-rust returns them (ProceduralOrActionFilter
//   JSON: {selector: [{type, arg}...], action?: {type, arg}}), applied now and after every DOM change.
// - generic hiding: the top frame sends the class names and ids it sees to the app (WebView2
//   chrome.webview.postMessage on Windows, webkit.messageHandlers.ytdCosmetic on Linux); the app
//   answers with hide(selectors) from adblock-rust's hidden_class_id_selectors, or generic(false)
//   when the page has a $generichide exception.
//
// The procedural operators follow uBO's static filter syntax, as Brave's content script does.
(function () {
  'use strict';
  if (window.__ytdCosmetic) return;
  var doc = document;
  var HIDE = 'display:none!important';
  var STYLE_ATTR = 'data-ytd-style';

  // ------------------------------------------------------------ style sheet
  var sheet = null; // the <style> element, made when the document has a root
  var rules = []; // every rule added, to fill a new <style> when the page removed ours
  var styles = {}; // style text -> its index for STYLE_ATTR
  var styleCount = 0;

  function insert(rule) {
    try {
      sheet.sheet.insertRule(rule, sheet.sheet.cssRules.length);
    } catch (e) {
      // a selector this browser does not know
    }
  }

  /** The <style> element in the document, made (again) when needed; null before the root exists. */
  function ensureSheet() {
    if (sheet && sheet.isConnected) return sheet;
    var root = doc.head || doc.documentElement;
    if (!root) return null;
    sheet = doc.createElement('style');
    sheet.setAttribute('data-ytd', '');
    root.appendChild(sheet);
    if (!sheet.sheet) return null;
    rules.forEach(insert);
    return sheet;
  }

  function addRule(rule) {
    rules.push(rule);
    observe(); // puts the <style> back when the page removes it
    var connected = sheet && sheet.isConnected;
    if (ensureSheet() && connected) insert(rule);
  }

  function css(text) {
    if (!text) return;
    text.split('\n').forEach(function (r) { if (r) addRule(r); });
  }

  var hidden = {};
  function hide(selectors) {
    (selectors || []).forEach(function (s) {
      if (hidden[s]) return;
      hidden[s] = 1;
      addRule(s + '{' + HIDE + '}');
    });
  }

  function styleIndex(style) {
    if (!(style in styles)) {
      styles[style] = ++styleCount;
      addRule('[' + STYLE_ATTR + '~="' + styleCount + '"]{' + style + '}');
    }
    return styles[style];
  }

  // ------------------------------------------------------------ procedural filters
  /** /re/flags as a RegExp, else null. */
  function regex(arg) {
    var m = /^\/(.*)\/([a-z]*)$/s.exec(arg);
    if (!m) return null;
    try { return new RegExp(m[1], m[2]); } catch (e) { return null; }
  }

  /** A text test: /regex/ or a plain substring. */
  function textTest(arg) {
    var re = regex(arg);
    return re ? function (t) { return re.test(t); } : function (t) { return t.indexOf(arg) !== -1; };
  }

  /** A value test: /regex/, else the exact value (`*` as a wildcard, as uBO does). */
  function valueTest(arg) {
    var v = arg.trim().replace(/^(["'])(.*)\1$/, '$2');
    var re = regex(v);
    if (!re) {
      re = new RegExp('^' + v.replace(/[.+?^${}()|[\]\\]/g, '\\$&').replace(/\*/g, '.*') + '$');
    }
    return function (t) { return re.test(t); };
  }

  function unquote(s) {
    return s.trim().replace(/^(["'])(.*)\1$/, '$2');
  }

  /** Split `name=value` at the first `=` that is outside a /regex/. */
  function splitAttr(arg) {
    var a = arg.trim();
    var i = 0;
    if (a[0] === '/') {
      i = 1;
      while (i < a.length && !(a[i] === '/' && a[i - 1] !== '\\')) i++;
    } else if (a[0] === '"' || a[0] === "'") {
      i = a.indexOf(a[0], 1);
      if (i < 0) i = 0;
    }
    var eq = a.indexOf('=', i);
    return eq < 0 ? [a, null] : [a.slice(0, eq), a.slice(eq + 1)];
  }

  function text(el) {
    return el.textContent || '';
  }

  function unique(list) {
    var out = [];
    var seen = new Set();
    list.forEach(function (el) {
      if (el && !seen.has(el)) {
        seen.add(el);
        out.push(el);
      }
    });
    return out;
  }

  /** Elements selected by `sel` relative to el: `sel` may start with a combinator or continue el's compound. */
  function relative(el, sel) {
    try {
      var parent = el.parentElement;
      if (!parent) return Array.prototype.slice.call(doc.querySelectorAll(':root' + sel));
      var k = Array.prototype.indexOf.call(parent.children, el) + 1;
      return Array.prototype.slice.call(parent.querySelectorAll(':scope > :nth-child(' + k + ')' + sel));
    } catch (e) {
      return [];
    }
  }

  var operators = {
    'css-selector': function (arg, first) {
      if (first) {
        return function () {
          try { return Array.prototype.slice.call(doc.querySelectorAll(arg)); } catch (e) { return []; }
        };
      }
      return function (els) {
        var out = [];
        els.forEach(function (el) { out.push.apply(out, relative(el, arg)); });
        return out;
      };
    },
    'has-text': function (arg) {
      var t = textTest(arg);
      return function (els) { return els.filter(function (el) { return t(text(el)); }); };
    },
    'min-text-length': function (arg) {
      var n = parseInt(arg, 10) || 0;
      return function (els) { return els.filter(function (el) { return text(el).length >= n; }); };
    },
    'matches-attr': function (arg) {
      var parts = splitAttr(arg);
      var nameRe = regex(unquote(parts[0]));
      var name = unquote(parts[0]);
      var value = parts[1] === null ? null : valueTest(parts[1]);
      return function (els) {
        return els.filter(function (el) {
          var attrs = el.attributes;
          for (var i = 0; i < attrs.length; i++) {
            var a = attrs[i];
            if (nameRe ? nameRe.test(a.name) : a.name === name) {
              if (value === null || value(a.value)) return true;
            }
          }
          return false;
        });
      };
    },
    'matches-path': function (arg) {
      var t = textTest(arg);
      return function (els) { return t(location.pathname + location.search) ? els : []; };
    },
    upward: function (arg) {
      var n = /^\d+$/.test(arg.trim()) ? parseInt(arg, 10) : 0;
      return function (els) {
        return unique(els.map(function (el) {
          if (n > 0) {
            var p = el;
            for (var i = 0; i < n && p; i++) p = p.parentElement;
            return p;
          }
          try { return el.parentElement && el.parentElement.closest(arg); } catch (e) { return null; }
        }));
      };
    },
    xpath: function (arg, first) {
      return function (els) {
        var out = [];
        (first ? [doc] : els).forEach(function (ctx) {
          try {
            var r = doc.evaluate(arg, ctx, null, 7 /* ORDERED_NODE_SNAPSHOT_TYPE */, null);
            for (var i = 0; i < r.snapshotLength; i++) {
              var node = r.snapshotItem(i);
              if (node.nodeType === 1) out.push(node);
            }
          } catch (e) {
            // invalid expression
          }
        });
        return out;
      };
    }
  };

  function matchesCss(pseudo) {
    return function (arg) {
      var i = arg.indexOf(':');
      if (i < 0) return function () { return []; };
      var prop = arg.slice(0, i).trim();
      var value = valueTest(arg.slice(i + 1));
      return function (els) {
        return els.filter(function (el) {
          var st = window.getComputedStyle(el, pseudo);
          return st && value(st.getPropertyValue(prop));
        });
      };
    };
  }
  operators['matches-css'] = matchesCss(null);
  operators['matches-css-before'] = matchesCss('::before');
  operators['matches-css-after'] = matchesCss('::after');

  /** Names of a remove-attr / remove-class argument: /regex/ or a|b|c. */
  function nameTest(arg) {
    var a = unquote(arg);
    var re = regex(a);
    if (re) return function (n) { return re.test(n); };
    var names = a.split('|').map(function (s) { return s.trim(); });
    return function (n) { return names.indexOf(n) !== -1; };
  }

  function compileAction(action) {
    if (!action) {
      return function (el) { mark(el, styleIndex(HIDE)); };
    }
    switch (action.type) {
      case 'remove':
        return function (el) { el.remove(); };
      case 'style':
        return function (el) { mark(el, styleIndex(action.arg)); };
      case 'remove-attr': {
        var attr = nameTest(action.arg);
        return function (el) {
          Array.prototype.slice.call(el.attributes).forEach(function (a) {
            if (attr(a.name)) el.removeAttribute(a.name);
          });
        };
      }
      case 'remove-class': {
        var cls = nameTest(action.arg);
        return function (el) {
          Array.prototype.slice.call(el.classList).forEach(function (c) {
            if (cls(c)) el.classList.remove(c);
          });
        };
      }
      default:
        return null;
    }
  }

  function mark(el, index) {
    var cur = (el.getAttribute(STYLE_ATTR) || '').split(' ').filter(Boolean);
    if (cur.indexOf(String(index)) === -1) {
      cur.push(String(index));
      el.setAttribute(STYLE_ATTR, cur.join(' '));
    }
  }

  /** One filter as a function that finds its elements, or null when it uses something unknown. */
  function compile(filter) {
    var ops = (filter.selector || []).slice();
    for (var i = 0; i < ops.length; i++) {
      if (!operators[ops[i].type] || typeof ops[i].arg !== 'string') return null;
    }
    // leading :matches-path() only tells on which pages the rest applies
    var gates = [];
    while (ops.length && ops[0].type === 'matches-path') gates.push(textTest(ops.shift().arg));
    if (ops.length && ops[0].type === 'css-selector') {
      // `:matches-path(/a) .ad` leaves " .ad": a selector on the whole document
      var first = ops[0].arg.replace(/^\s*>?\s*/, '');
      ops[0] = { type: 'css-selector', arg: first || '*' };
    } else if (ops.length && ops[0].type !== 'xpath') {
      // a filter that starts with an operator applies it to every element (as uBO does)
      ops.unshift({ type: 'css-selector', arg: '*' });
    }
    var steps = ops.map(function (op, k) { return operators[op.type](op.arg, k === 0); });
    var act = compileAction(filter.action);
    if (!steps.length || !act) return null;
    return {
      find: function () {
        var path = location.pathname + location.search;
        for (var g = 0; g < gates.length; g++) if (!gates[g](path)) return [];
        var els = [];
        for (var j = 0; j < steps.length; j++) {
          els = steps[j](els);
          if (!els.length) return els;
        }
        return unique(els);
      },
      act: act,
      done: new WeakSet()
    };
  }

  var filters = [];
  var scheduled = false;

  function runFilters() {
    scheduled = false;
    if (!doc.documentElement) return;
    filters.forEach(function (f) {
      var els;
      try { els = f.find(); } catch (e) { return; }
      els.forEach(function (el) {
        if (f.done.has(el)) return;
        f.done.add(el);
        try { f.act(el); } catch (e) { /* ignore */ }
      });
    });
  }

  function schedule() {
    if (scheduled || !filters.length) return;
    scheduled = true;
    setTimeout(runFilters, 50);
  }

  function procedural(list) {
    (list || []).forEach(function (f) {
      var c = compile(f);
      if (c) filters.push(c);
    });
    if (filters.length) {
      observe();
      schedule();
    }
  }

  // ------------------------------------------------------------ generic class/id hiding
  var channel = null;
  if (window === window.top) {
    if (window.chrome && window.chrome.webview && typeof window.chrome.webview.postMessage === 'function') {
      // a string: wry, which reads the messages first for Tauri, stops WebView2 on an object
      channel = function (m) { window.chrome.webview.postMessage(JSON.stringify(m)); };
    } else if (window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.ytdCosmetic) {
      channel = function (m) { window.webkit.messageHandlers.ytdCosmetic.postMessage(JSON.stringify(m)); };
    }
  }
  var MAX_SEND = 1000;
  var seenClasses = new Set();
  var seenIds = new Set();
  var newClasses = [];
  var newIds = [];
  var sendTimer = 0;
  var generic = !!channel;

  function collect(el) {
    if (el.nodeType !== 1) return;
    var id = el.id;
    if (id && typeof id === 'string' && !seenIds.has(id)) {
      seenIds.add(id);
      newIds.push(id);
    }
    var list = el.classList;
    if (list) {
      for (var i = 0; i < list.length; i++) {
        var c = list[i];
        if (!seenClasses.has(c)) {
          seenClasses.add(c);
          newClasses.push(c);
        }
      }
    }
  }

  function collectTree(node) {
    if (node.nodeType !== 1) return;
    collect(node);
    var all = node.querySelectorAll('[class],[id]');
    for (var i = 0; i < all.length; i++) collect(all[i]);
  }

  function send() {
    sendTimer = 0;
    if (!generic || (!newClasses.length && !newIds.length)) return;
    var classes = newClasses.splice(0, MAX_SEND);
    var ids = newIds.splice(0, MAX_SEND);
    try {
      channel({ ytd: 'cosmetic', url: location.href, classes: classes, ids: ids });
    } catch (e) {
      generic = false;
      return;
    }
    if (newClasses.length || newIds.length) queueSend();
  }

  function queueSend() {
    if (generic && !sendTimer && (newClasses.length || newIds.length)) sendTimer = setTimeout(send, 100);
  }

  // ------------------------------------------------------------ DOM changes
  var observer = null;
  function observe() {
    if (observer || typeof MutationObserver !== 'function') return;
    observer = new MutationObserver(function (records) {
      if (generic) {
        for (var i = 0; i < records.length; i++) {
          var r = records[i];
          if (r.type === 'attributes') {
            collect(r.target);
          } else {
            for (var j = 0; j < r.addedNodes.length; j++) collectTree(r.addedNodes[j]);
          }
        }
        queueSend();
      }
      schedule();
      if (rules.length && !(sheet && sheet.isConnected)) ensureSheet();
    });
    observer.observe(doc, { childList: true, subtree: true, attributes: true, attributeFilter: ['class', 'id'] });
  }

  function start() {
    ensureSheet();
    if (generic && doc.documentElement) {
      collectTree(doc.documentElement);
      queueSend();
    }
    schedule();
  }

  if (generic) observe();
  if (doc.readyState === 'loading') {
    doc.addEventListener('DOMContentLoaded', start, { once: true });
    // the root exists before DOMContentLoaded: hiding rules wait for it, not for the whole page
    doc.addEventListener('readystatechange', ensureSheet, { once: true });
  } else {
    start();
  }

  Object.defineProperty(window, '__ytdCosmetic', {
    value: Object.freeze({
      css: css,
      hide: hide,
      procedural: procedural,
      generic: function (on) {
        generic = !!on && !!channel;
        if (!generic) {
          newClasses = [];
          newIds = [];
        }
      }
    }),
    configurable: false,
    writable: false,
    enumerable: false
  });
})();
