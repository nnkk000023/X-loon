/**
 * X (Twitter) Ad-Block Response Filter for Loon 3.5.1+
 * Compatible with JavaScriptCore (iOS/iPadOS/macOS) and standalone test runners.
 */
(function () {
  "use strict";

  var DEFAULT_CONFIG = {
    remove_promoted_tweets: true,
    remove_promoted_trends: true,
    remove_video_ads: true,
    remove_upsell: true,
    remove_recommendations: false,
    debug_log: false
  };

  function toBoolean(value, fallback) {
    if (typeof value === "boolean") {
      return value;
    }
    if (typeof value === "number") {
      return value !== 0;
    }
    if (typeof value === "string") {
      var normalized = value.trim().toLowerCase();
      if (normalized === "true" || normalized === "1" || normalized === "yes") {
        return true;
      }
      if (normalized === "false" || normalized === "0" || normalized === "no") {
        return false;
      }
    }
    return fallback;
  }

  function parseArguments(rawArg) {
    var cfg = {
      remove_promoted_tweets: DEFAULT_CONFIG.remove_promoted_tweets,
      remove_promoted_trends: DEFAULT_CONFIG.remove_promoted_trends,
      remove_video_ads: DEFAULT_CONFIG.remove_video_ads,
      remove_upsell: DEFAULT_CONFIG.remove_upsell,
      remove_recommendations: DEFAULT_CONFIG.remove_recommendations,
      debug_log: DEFAULT_CONFIG.debug_log
    };

    if (rawArg === null || typeof rawArg === "undefined") {
      return cfg;
    }

    var source = null;
    if (typeof rawArg === "object") {
      source = rawArg;
    } else if (typeof rawArg === "string") {
      var trimmed = rawArg.trim();
      if (!trimmed) {
        return cfg;
      }
      if (trimmed.charAt(0) === "{") {
        try {
          source = JSON.parse(trimmed);
        } catch (e) {
          source = null;
        }
      } else {
        source = {};
        var pairs = trimmed.split("&");
        for (var i = 0; i < pairs.length; i++) {
          var part = pairs[i];
          if (!part) {
            continue;
          }
          var eqIdx = part.indexOf("=");
          if (eqIdx === -1) {
            continue;
          }
          var k = decodeURIComponent(part.slice(0, eqIdx).trim());
          var v = decodeURIComponent(part.slice(eqIdx + 1).trim());
          source[k] = v;
        }
      }
    }

    if (source && typeof source === "object") {
      var keys = Object.keys(DEFAULT_CONFIG);
      for (var j = 0; j < keys.length; j++) {
        var key = keys[j];
        if (Object.prototype.hasOwnProperty.call(source, key) && source[key] !== null && typeof source[key] !== "undefined") {
          cfg[key] = toBoolean(source[key], cfg[key]);
        }
      }
    }

    return cfg;
  }

  function isPlainObject(val) {
    return val !== null && typeof val === "object" && !Array.isArray(val);
  }

  function getEntryContainer(entry) {
    if (!isPlainObject(entry)) {
      return null;
    }
    if (isPlainObject(entry.content)) {
      return entry.content;
    }
    if (isPlainObject(entry.item)) {
      return entry.item;
    }
    return null;
  }

  function getItemContent(container) {
    if (!isPlainObject(container)) {
      return null;
    }
    if (isPlainObject(container.itemContent)) {
      return container.itemContent;
    }
    if (isPlainObject(container.content)) {
      return container.content;
    }
    if (isPlainObject(container.item) && isPlainObject(container.item.content)) {
      return container.item.content;
    }
    return null;
  }

  function isCursorEntry(entry) {
    if (!isPlainObject(entry)) {
      return false;
    }
    var entryId = typeof entry.entryId === "string" ? entry.entryId : "";
    if (/^cursor[-_]/i.test(entryId)) {
      return true;
    }
    var container = getEntryContainer(entry);
    if (!container) {
      return false;
    }
    if (
      container.__typename === "TimelineTimelineCursor" ||
      container.entryType === "TimelineTimelineCursor" ||
      container.itemType === "TimelineTimelineCursor"
    ) {
      return true;
    }
    if (isPlainObject(container.operation) && container.operation.cursor) {
      return true;
    }
    var itemContent = getItemContent(container);
    if (
      itemContent &&
      (itemContent.__typename === "TimelineTimelineCursor" ||
        itemContent.itemType === "TimelineTimelineCursor" ||
        isPlainObject(itemContent.cursor))
    ) {
      return true;
    }
    return false;
  }

  function hasPromotedClientEvent(clientEventInfo) {
    if (!isPlainObject(clientEventInfo)) {
      return false;
    }
    if (typeof clientEventInfo.component === "string" && /promoted|ad_slot/i.test(clientEventInfo.component)) {
      return true;
    }
    if (
      isPlainObject(clientEventInfo.details) &&
      isPlainObject(clientEventInfo.details.timelinesDetails) &&
      typeof clientEventInfo.details.timelinesDetails.injectionType === "string" &&
      /promoted|advert/i.test(clientEventInfo.details.timelinesDetails.injectionType)
    ) {
      return true;
    }
    return false;
  }

  function hasPromotedSignal(obj) {
    if (!isPlainObject(obj)) {
      return false;
    }
    if (
      obj.promotedMetadata ||
      obj.promoted_metadata ||
      obj.promotedTrendMetadata ||
      obj.promoted_trend_metadata ||
      obj.advertiser_results
    ) {
      return true;
    }
    if (
      obj.ad_id &&
      (obj.impression_id ||
        obj.disclosure_type ||
        obj.ad_metadata ||
        obj.creative_id ||
        obj.is_promoted ||
        /promoted|ad/i.test(String(obj.type || obj.__typename || "")))
    ) {
      return true;
    }
    if (hasPromotedClientEvent(obj.clientEventInfo)) {
      return true;
    }
    return false;
  }

  function isPromotedTweetEntry(entry) {
    if (!isPlainObject(entry) || isCursorEntry(entry)) {
      return false;
    }
    var entryId = typeof entry.entryId === "string" ? entry.entryId : "";
    if (/^(?:promoted[-_]?tweet|promoted-|tweet-promoted)/i.test(entryId) || /-promoted-tweet-/i.test(entryId)) {
      return true;
    }

    var container = getEntryContainer(entry);
    if (hasPromotedSignal(container)) {
      return true;
    }

    var itemContent = getItemContent(container);
    if (hasPromotedSignal(itemContent)) {
      return true;
    }

    if (itemContent) {
      var tweetResult = isPlainObject(itemContent.tweet_results) ? itemContent.tweet_results.result : null;
      if (hasPromotedSignal(tweetResult)) {
        return true;
      }
      if (tweetResult && hasPromotedSignal(tweetResult.tweet)) {
        return true;
      }
      if (hasPromotedSignal(itemContent.tweet)) {
        return true;
      }
    }

    if (container && isPlainObject(container.item) && isPlainObject(container.item.content)) {
      if (hasPromotedSignal(container.item.content.tweet)) {
        return true;
      }
    }

    if (hasPromotedClientEvent(entry.clientEventInfo)) {
      return true;
    }

    return false;
  }

  function isPromotedTrendEntry(entry) {
    if (!isPlainObject(entry) || isCursorEntry(entry)) {
      return false;
    }
    var entryId = typeof entry.entryId === "string" ? entry.entryId : "";
    if (/^(?:promoted-trend-|trend-promoted-)/i.test(entryId)) {
      return true;
    }

    var container = getEntryContainer(entry);
    var itemContent = getItemContent(container);

    var candidates = [container, itemContent];
    if (itemContent && isPlainObject(itemContent.trend)) {
      candidates.push(itemContent.trend);
    }
    if (container && isPlainObject(container.item) && isPlainObject(container.item.content)) {
      candidates.push(container.item.content);
      if (isPlainObject(container.item.content.trend)) {
        candidates.push(container.item.content.trend);
      }
    }

    for (var i = 0; i < candidates.length; i++) {
      var c = candidates[i];
      if (!isPlainObject(c)) {
        continue;
      }
      if (
        c.promotedMetadata ||
        c.promoted_metadata ||
        c.promotedTrendMetadata ||
        c.promoted_trend_metadata ||
        c.promoted_content ||
        c.advertiser_results
      ) {
        return true;
      }
      if (hasPromotedClientEvent(c.clientEventInfo)) {
        return true;
      }
      if (
        (c.__typename === "TimelineTrend" || c.itemType === "TimelineTrend" || isPlainObject(c.trend_metadata)) &&
        hasPromotedSignal(c)
      ) {
        return true;
      }
    }

    return false;
  }

  function isUpsellEntry(entry) {
    if (!isPlainObject(entry) || isCursorEntry(entry)) {
      return false;
    }
    var entryId = typeof entry.entryId === "string" ? entry.entryId : "";
    if (/^(?:premium-upsell|verified-upsell|blue-upsell|grok-upsell|superfollows|creator-subscriptions)/i.test(entryId)) {
      return true;
    }

    var container = getEntryContainer(entry);
    var itemContent = getItemContent(container);
    var promptPattern = /premium|subscribe|verified|grok|blue|upsell|superfollow/i;

    var isMessagePrompt = /^messageprompt-/i.test(entryId);
    var candidates = [container, itemContent];
    for (var i = 0; i < candidates.length; i++) {
      var c = candidates[i];
      if (!isPlainObject(c)) {
        continue;
      }
      if (c.__typename === "TimelinePrompt" || c.__typename === "TimelineMessagePrompt" || c.itemType === "TimelinePrompt" || c.itemType === "TimelineMessagePrompt") {
        isMessagePrompt = true;
      }
    }

    if (!isMessagePrompt) {
      return false;
    }

    for (var j = 0; j < candidates.length; j++) {
      var node = candidates[j];
      if (!isPlainObject(node)) {
        continue;
      }
      if (isPlainObject(node.clientEventInfo)) {
        if (typeof node.clientEventInfo.component === "string" && promptPattern.test(node.clientEventInfo.component)) {
          return true;
        }
        if (typeof node.clientEventInfo.element === "string" && promptPattern.test(node.clientEventInfo.element)) {
          return true;
        }
      }
      var contentNode = isPlainObject(node.content) ? node.content : node;
      var headerText = extractText(contentNode.headerText || contentNode.header);
      var bodyText = extractText(contentNode.bodyText || contentNode.body);
      if (promptPattern.test(headerText) || promptPattern.test(bodyText)) {
        return true;
      }
    }

    return false;
  }

  function extractText(val) {
    if (typeof val === "string") {
      return val;
    }
    if (isPlainObject(val) && typeof val.text === "string") {
      return val.text;
    }
    return "";
  }

  function isRecommendationEntry(entry) {
    if (!isPlainObject(entry) || isCursorEntry(entry)) {
      return false;
    }
    var entryId = typeof entry.entryId === "string" ? entry.entryId : "";
    if (
      /^(?:who-to-follow|who-to-subscribe|connect-module|topics-module|topic-follow-prompt|communities-to-join|lists-to-follow)-/i.test(
        entryId
      )
    ) {
      return true;
    }

    var container = getEntryContainer(entry);
    var itemContent = getItemContent(container);
    var nodes = [entry, container, itemContent];
    var targetTypes = {
      WhoToFollow: true,
      WhoToSubscribe: true,
      TopicFollowPrompt: true,
      RankedOrganicProduct: true
    };

    for (var i = 0; i < nodes.length; i++) {
      var n = nodes[i];
      if (
        isPlainObject(n) &&
        isPlainObject(n.clientEventInfo) &&
        isPlainObject(n.clientEventInfo.details) &&
        isPlainObject(n.clientEventInfo.details.timelinesDetails)
      ) {
        var inj = n.clientEventInfo.details.timelinesDetails.injectionType;
        if (typeof inj === "string" && targetTypes[inj]) {
          return true;
        }
      }
    }

    return false;
  }

  function classifyAndCheckRemoval(entry, cfg, stats) {
    if (!isPlainObject(entry) || isCursorEntry(entry)) {
      return false;
    }
    if (cfg.remove_promoted_tweets && isPromotedTweetEntry(entry)) {
      stats.promotedTweets += 1;
      stats.total += 1;
      return true;
    }
    if (cfg.remove_promoted_trends && isPromotedTrendEntry(entry)) {
      stats.promotedTrends += 1;
      stats.total += 1;
      return true;
    }
    if (cfg.remove_upsell && isUpsellEntry(entry)) {
      stats.upsells += 1;
      stats.total += 1;
      return true;
    }
    if (cfg.remove_recommendations && isRecommendationEntry(entry)) {
      stats.recommendations += 1;
      stats.total += 1;
      return true;
    }
    return false;
  }

  function cleanModuleItems(items, cfg, stats) {
    if (!Array.isArray(items)) {
      return items;
    }
    var kept = [];
    for (var i = 0; i < items.length; i++) {
      var item = items[i];
      if (classifyAndCheckRemoval(item, cfg, stats)) {
        continue;
      }
      kept.push(item);
    }
    return kept;
  }

  function processEntry(entry, cfg, stats) {
    if (!isPlainObject(entry) || isCursorEntry(entry)) {
      return true;
    }
    if (classifyAndCheckRemoval(entry, cfg, stats)) {
      return false;
    }

    var container = getEntryContainer(entry);
    if (container) {
      if (Array.isArray(container.items) && container.items.length > 0) {
        var origLen = container.items.length;
        container.items = cleanModuleItems(container.items, cfg, stats);
        if (origLen > 0 && container.items.length === 0) {
          stats.emptyModules += 1;
          stats.total += 1;
          return false;
        }
      }
      if (isPlainObject(container.timelineModule) && Array.isArray(container.timelineModule.items) && container.timelineModule.items.length > 0) {
        var origV2Len = container.timelineModule.items.length;
        container.timelineModule.items = cleanModuleItems(container.timelineModule.items, cfg, stats);
        if (origV2Len > 0 && container.timelineModule.items.length === 0) {
          stats.emptyModules += 1;
          stats.total += 1;
          return false;
        }
      }
    }

    return true;
  }

  function cleanInstructions(instructions, cfg, stats) {
    if (!Array.isArray(instructions)) {
      return instructions;
    }
    var keptInstructions = [];
    for (var i = 0; i < instructions.length; i++) {
      var inst = instructions[i];
      if (!isPlainObject(inst)) {
        keptInstructions.push(inst);
        continue;
      }

      var dropInstruction = false;

      if (Array.isArray(inst.entries)) {
        var filtered = [];
        for (var j = 0; j < inst.entries.length; j++) {
          var entry = inst.entries[j];
          if (processEntry(entry, cfg, stats)) {
            filtered.push(entry);
          }
        }
        inst.entries = filtered;
      }

      if (isPlainObject(inst.addEntries) && Array.isArray(inst.addEntries.entries)) {
        var filteredLegacy = [];
        for (var k = 0; k < inst.addEntries.entries.length; k++) {
          var legEntry = inst.addEntries.entries[k];
          if (processEntry(legEntry, cfg, stats)) {
            filteredLegacy.push(legEntry);
          }
        }
        inst.addEntries.entries = filteredLegacy;
      }

      if (Array.isArray(inst.moduleItems)) {
        inst.moduleItems = cleanModuleItems(inst.moduleItems, cfg, stats);
      }

      if (
        (inst.type === "TimelineReplaceEntry" || inst.type === "TimelinePinEntry") &&
        isPlainObject(inst.entry)
      ) {
        if (!processEntry(inst.entry, cfg, stats)) {
          dropInstruction = true;
        }
      }

      if (isPlainObject(inst.replaceEntry) && isPlainObject(inst.replaceEntry.entry)) {
        if (!processEntry(inst.replaceEntry.entry, cfg, stats)) {
          dropInstruction = true;
        }
      }

      if (!dropInstruction) {
        keptInstructions.push(inst);
      }
    }
    return keptInstructions;
  }

  function cleanVideoConfig(obj, cfg, stats) {
    if (!cfg.remove_video_ads || !isPlainObject(obj)) {
      return;
    }
    if (!isPlainObject(obj.track)) {
      return;
    }
    var track = obj.track;
    var adKeys = ["vmapUrl", "vmap_url", "dynamic_ads", "preroll", "preroll_metadata", "ads_info"];
    for (var i = 0; i < adKeys.length; i++) {
      var key = adKeys[i];
      if (Object.prototype.hasOwnProperty.call(track, key) && track[key] !== null && typeof track[key] !== "undefined") {
        delete track[key];
        stats.videoAds += 1;
        stats.total += 1;
      }
    }
    for (var j = 0; j < adKeys.length; j++) {
      var topKey = adKeys[j];
      if (Object.prototype.hasOwnProperty.call(obj, topKey) && obj[topKey] !== null && typeof obj[topKey] !== "undefined") {
        delete obj[topKey];
        stats.videoAds += 1;
        stats.total += 1;
      }
    }
  }

  function cleanLegacyTrends(obj, cfg, stats) {
    if (!cfg.remove_promoted_trends || !isPlainObject(obj) || !Array.isArray(obj.trends)) {
      return;
    }
    var kept = [];
    for (var i = 0; i < obj.trends.length; i++) {
      var trend = obj.trends[i];
      if (isPlainObject(trend) && (trend.promoted_content || trend.promotedMetadata || trend.promoted_metadata)) {
        stats.promotedTrends += 1;
        stats.total += 1;
        continue;
      }
      kept.push(trend);
    }
    obj.trends = kept;
  }

  function walkAndClean(node, cfg, stats, visited) {
    if (node === null || typeof node !== "object") {
      return;
    }
    if (visited.has(node)) {
      return;
    }
    visited.add(node);

    if (Array.isArray(node)) {
      for (var i = 0; i < node.length; i++) {
        walkAndClean(node[i], cfg, stats, visited);
      }
      return;
    }

    if (Array.isArray(node.instructions)) {
      node.instructions = cleanInstructions(node.instructions, cfg, stats);
    }

    cleanVideoConfig(node, cfg, stats);
    cleanLegacyTrends(node, cfg, stats);

    var keys = Object.keys(node);
    for (var j = 0; j < keys.length; j++) {
      var k = keys[j];
      if (k === "instructions" || k === "trends") {
        continue;
      }
      var child = node[k];
      if (child !== null && typeof child === "object") {
        walkAndClean(child, cfg, stats, visited);
      }
    }
  }

  function processResponse(url, rawBody, args) {
    if (typeof rawBody !== "string" || !rawBody) {
      return null;
    }
    var data;
    try {
      data = JSON.parse(rawBody);
    } catch (e) {
      return null;
    }
    if (data === null || typeof data !== "object") {
      return null;
    }

    var cfg = parseArguments(args);
    var stats = {
      promotedTweets: 0,
      promotedTrends: 0,
      videoAds: 0,
      upsells: 0,
      recommendations: 0,
      emptyModules: 0,
      total: 0
    };

    var visited = typeof WeakSet !== "undefined" ? new WeakSet() : { has: function () { return false; }, add: function () {} };
    walkAndClean(data, cfg, stats, visited);

    if (stats.total > 0) {
      if (cfg.debug_log && typeof console !== "undefined" && typeof console.log === "function") {
        console.log(
          "[X-AdBlock] " +
            (url || "") +
            " -> removed total=" +
            stats.total +
            " (tweets=" +
            stats.promotedTweets +
            ", trends=" +
            stats.promotedTrends +
            ", video=" +
            stats.videoAds +
            ", upsell=" +
            stats.upsells +
            ", rec=" +
            stats.recommendations +
            ", emptyModules=" +
            stats.emptyModules +
            ")"
        );
      }
      return JSON.stringify(data);
    }

    return null;
  }

  if (typeof globalThis !== "undefined") {
    globalThis.__XAdBlock = {
      parseArguments: parseArguments,
      processResponse: processResponse
    };
  }

  if (typeof $done === "function" && typeof $response !== "undefined") {
    var reqUrl = typeof $request !== "undefined" && $request && $request.url ? $request.url : "";
    var argVal = typeof $argument !== "undefined" ? $argument : null;
    var updatedBody = processResponse(reqUrl, $response.body, argVal);
    if (updatedBody !== null) {
      $done({ body: updatedBody });
    } else {
      $done({});
    }
  }
})();
