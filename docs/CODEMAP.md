# Piquet code map

Made by `python3 intel.py codemap` from the code itself (59d01b1). Each section is a `# ====` header in intel.py or a file in piquet/.

## settings and shared state

`piquet/core.py`, lines 23–334. Where Piquet lives and which version runs, config.json with its local overrides, the word lists, the time zone and standby. Every other part reads these.

- **Settings:** `timezone`
- **Functions (16):** `mac_certs`, `code_files`, `web_files`, `git`, `code_version`, `running_as_service`, `started_by_service`, `fact_path`, `conflicts_doc`, `lex_load`, `share`, `standby`, `setup_pending`, `zone`, `system_zone_name`, `pin_zone`

## live activity

`piquet/core.py`, lines 335–466. Every request Piquet sends with the reply it got, every step a pull takes and every console line, for the activity panel behind the status at the top of the page. Replies are kept gzipped under data/traffic: the newest `keep` entries, and apart from them the newest `keep_failed` failures, so a busy crawl cannot push out last night's refusals. The index survives restarts.

- **Settings:** `traffic`
- **Functions (6):** `traffic_failed`, `traffic_add`, `traffic_compact`, `traffic_load`, `traffic_note`, `log`

## activity log

`piquet/core.py`, lines 467–574. Every action Piquet takes and how it went: pulls, briefs, pushes, emails, phone requests and the replies to them, updates, purges, restarts, and every error with its message and traceback. Rows wait in a queue and a writer thread saves them every two seconds, so recording never holds up the work or waits on a busy database. The same message again within 10 minutes adds to the earlier row's count instead of a new row. Kept 14 days, shown on the Log page.

- **Functions (5):** `record`, `flush_events`, `error_key`, `log_query`, `event_writer`

## storage

`piquet/core.py`, lines 575–925.

- **Settings:** `families_off`, `health`, `quarantine_lifted`
- **Functions (18):** `db_connect`, `db_close_thread`, `db_open_files`, `db_raise_file_limit`, `db_sweeper`, `_thread_run`, `db_compact`, `db_incremental`, `db`, `db_schema`, `kv_set`, `kv_get`, `family_on`, `withheld`, `quarantine_view`, `quarantine_set`, `save_articles`, `merge_health`

## network log

`piquet/core.py`, lines 926–1043. Every request Piquet sends: when, to which site, for which feature, its status and the bytes each way, kept NET_KEEP_DAYS and at most NET_MAX_ROWS rows. A request that carries something out (a body, a key, a login) is an upload and lists the fields it sent, never their values. Mail goes out past urllib and is noted by hand.

- **Functions (5):** `upload_fields`, `net_note`, `net_flush`, `net_query`, `net_csv`

## fetching

`piquet/core.py`, lines 1044–2825.

- **Sends:** Chrome page loads, web requests
- **Sites:** developers.cloudflare.com, docs.abuseipdb.com, github.com, ntfy.sh, security.cloudflare-dns.com, support.google.com
- **Settings:** `abuseipdb_check`, `adv_rules`, `browser`, `chrome_refused`, `crawl_identity`, `dns_flags`, `ip_guard_block`, `ip_guard_dns`, `ipr_acted`, `ipr_days`, `ipr_drop`, `ipr_guard`, `ipr_samples`, `max_connections`, `max_kbps`, `project_url`, `pulls_paused`, `requests_per_second`, `secure_dns`, `svc_use`, `timeout`, `user_agent`
- **Functions (78):** `private_host`, `private_target`, `pull_check`, `pull_sleep`, `mark_data`, `stack_svg`, `stack_mark`, `masked_url`, `_headers`, `standby_refuses`, `traffic_refused`, `logged_call`, `crawl_honest`, `honest_headers`, `iri`, `ip_flagged`, `dns_flag_base`, `dns_flagged`, `chrome_refused`, `chrome_refused_mark`, `ip_guard_view`, `ipr_api`, `ipr_baseline`, `ip_reputation`, `ipr_trend`, `ipr_guard`, `ipr_guard_save`, `ipr_act`, `ipr_watch`, `ipr_drop_view`, `refusal_classify`, `refusal_note`, `refusal_from_error`, `adv_rules`, `adv_rules_set`, `adv_hold`, `google_family`, `google_flagged`, `host_rest`, `net_pace` …

## parsing

`piquet/core.py`, lines 2826–3277.

- **Functions (17):** `parse`, `ld_article`, `parse_dt`, `url_date`, `text_date`, `ld_any_date`, `visible_date`, `_safe_dt`, `join`, `canon`, `fetch_form`, `is_article`, `clean`, `strip_site`, `unboiler`, `page_authors`, `extract`

## source registry

`piquet/core.py`, lines 3278–3302.

- **Functions (2):** `guess_cc`, `blocked`

## article pictures

`piquet/core.py`, lines 3303–3452.

- **Sends:** Chrome page loads, web requests
- **Functions (6):** `img_url_ok`, `page_image`, `img_size`, `redraw_jpeg`, `fetch_image`, `pic_held`

## the host machine

`piquet/core.py`, lines 3453–3574. Piquet shares a small machine (a Pi, often) with whatever else runs on it. Heavy work (Chrome pages, PDF printing, story traces and the other optional pulls) waits while the machine is hot, short of memory or disk, or already busy, so Piquet never pushes it over. Briefs, alerts and the core news pulls still run. Thresholds can be changed in config.json under "machine".

- **Settings:** `machine`
- **Functions (5):** `os_memory`, `cpu_busy`, `host_view`, `host_strain`, `host_hard_strain`

## recently deleted

`piquet/core.py`, lines 3575–3716. A deleted report goes to Recently deleted for TRASH_DAYS, whole, and Restore puts it back as it was; the purge empties what is older. Each kind names its table and columns, so a restore writes the same row back.

- **Functions (7):** `_trash_table`, `trash_put`, `trash_list`, `trash_restore`, `trash_expire`, `_trash_slug`, `trash_keep`

## editor revisions, save conflicts, provenance

`piquet/core.py`, lines 3717–3990. Every editor's save keeps a revision: a copy of the whole document as saved, compressed. Saves by the same person within REV_GAP of the revision they started fold into it, so typing does not make hundreds; a revision is kept REV_KEEP deep and REV_MAX_BYTES at most a document (the newest always). An editor saved by its Save button keeps every save as its own revision. Restore saves the old copy as a new revision, so nothing restored over is lost. The original document stays where it always was: revisions only add.

- **Functions (16):** `edit_actor`, `edit_v`, `_rev_table`, `_rev_raw`, `rev_put`, `rev_list`, `rev_get`, `rev_drop`, `_diff_label`, `_diff_short`, `doc_diff`, `rev_compare`, `rev_restore`, `prov_src`, `prov_clean`, `prov_items`

## sends that go once

`piquet/core.py`, lines 3991–4030. Each send dialog carries a key of its own: a second press, a double tap or a retried request with the same key gets the first send's answer instead of sending again. A failed send frees its key, so Retry sends. Kept 30 minutes.

- **Functions (1):** `send_once`

## source registry: every outlet Piquet reads

`piquet/sources.py`, lines 15–222. Every outlet Piquet reads, from sources.txt and the reader's own lists, by name and by domain. The outlets it never reads (BLOCK) are in piquet/core.py.

- **Sends:** web requests
- **Settings:** `auto_max_articles`, `auto_seed_limit`, `feeds`, `my_sources`, `profile`, `seeds:`, `sources`, `sources_off`, `tier2_max_articles`
- **Functions (2):** `outlet_owners`, `discover_seeds`

## sitemaps and embedded links

`piquet/sources.py`, lines 223–309.

- **Sends:** web requests
- **Settings:** `sitemaps:`
- **Functions (5):** `fetch_xml`, `find_sitemaps`, `_tag`, `sitemap_entries`, `page_links`

## crawling

`piquet/sources.py`, lines 310–311.


## the reader's own sources

`piquet/sources.py`, lines 312–396.

- **Sends:** web requests
- **Functions (3):** `source_kind`, `my_source`, `test_source`

## social accounts

`piquet/sources.py`, lines 397–697. Public accounts the reader follows: Reddit, Bluesky, Mastodon, YouTube and Telegram. Their posts go on the Social page, not into the news picture, since a post is not reporting. X, Facebook, Instagram, Threads, TikTok and Truth Social give nothing without a login.

- **Sends:** pushes to phones (ntfy), Chrome page loads, web requests
- **Sites:** bsky.app, facebook.com, reddit.com, t.me, threads.com, x.com, youtube.com
- **Settings:** `social`, `social_posts`, `social_state`
- **Functions (13):** `social_feed`, `vis_lines`, `tidy_post`, `x_posts`, `threads_posts`, `facebook_posts`, `chrome_social`, `telegram_posts`, `social_items`, `store_posts`, `keep_posts`, `social_cycle`, `social_view`

## feeds (RSS, Atom, RDF)

`piquet/sources.py`, lines 698–1475. A site's feed is the cheapest and least blocked way in: one small file lists its latest stories, often with the full text, and an unchanged feed costs a single empty reply.

- **Sends:** Chrome page loads, web requests
- **Settings:** `browser`, `browser_last`, `browser_log`, `delay_seconds`, `failed_backoff_hours`, `feedhttp:`, `feeds:`, `follow_links`, `headline_max_per_source`, `health`, `max_age_hours`, `max_articles_per_source`, `my_sources`, `per_site_parallel`, `promote_min_articles`, `promote_min_hits`, `promote_per_cycle`, `retention_days`, `retry_failed_hours`, `source_budget_seconds`, `sources_off`, `timeout`, `workers`
- **Functions (19):** `html_text`, `feed_time`, `feed_root`, `parse_feed`, `fetch_feed`, `find_feeds`, `feed_article`, `crawl_source`, `browser_pass`, `source_rows`, `source_off`, `sources_export`, `sources_import`, `ago_text`, `record_outbound`, `brief_gap_hours`, `feeds_cycle`, `run_crawl`, `promote`

## GDELT (tier 3)

`piquet/sources.py`, lines 1476–1879.

- **Sends:** web requests
- **Sites:** data.gdeltproject.org
- **Settings:** `gdelt`, `gdelt_last`, `gdelt_search_checkpoint`, `gdelt_search_last`, `health`, `workers`
- **Functions (15):** `title_relevance`, `gdelt_file`, `_gdelt_checkpoint_valid`, `gdelt_search_cycle`, `gdelt_term_ok`, `gdelt_families`, `gdelt_search_terms`, `gdelt_per_search`, `gdelt_chunks`, `gdelt_merge`, `gdelt_fallback_on`, `gdelt_cycle`, `gdelt_files_cycle`, `enrich`, `full_text`

## topics

`piquet/sources.py`, lines 1880–2479.

- **Sends:** web requests
- **Sites:** api.gdeltproject.org
- **Settings:** `gdelt`, `gdelt_not_before`, `health`, `topic_fetch_workers`, `topic_gdelt_max`, `topic_hours`, `topic_per_source`, `topic_runs`, `topics`, `walled_hours`, `workers`
- **Functions (21):** `gdoc_gap`, `gdelt_not_before`, `gdelt_cooling`, `gdoc_q`, `gdoc_note`, `gdoc_get`, `topic_terms`, `all_topics`, `gdelt_forms`, `gdelt_doc`, `gdelt_url`, `gdelt_split`, `_search_gdelt`, `_search_gnews`, `chamber_ready`, `revolver`, `topic_crawl`, `walled_cycle`, `topics_presearch`, `topics_cycle`, `watch_topic`

## politics

`piquet/politics.py`, lines 15–641. Congress, the courts, the White House and agencies, and the statehouses the reader picks. Every state has a statehouse newsroom with a feed (most are States Newsroom papers) and a supreme court whose opinions CourtListener publishes. Filters keep it to what the reader asked for.

- **Sends:** web requests
- **Sites:** congress.gov, courtlistener.com, federalregister.gov, feeds.npr.org, govinfo.gov, news.ballotpedia.org, rollcall.com, rss.politico.com, scotusblog.com, stateline.org, thehill.com
- **Settings:** `pol_docs`, `pol_docs_at`
- **Functions (24):** `shared_words`, `pol_rx`, `pol_focus`, `us_event`, `pol_cfg`, `interests`, `faiths`, `sports_list`, `leans`, `desks`, `interest_cfg`, `interest_picks`, `interest_src`, `interest_sources`, `lean_domains`, `flag_terms`, `interest_topics`, `pol_sources`, `politics_cycle`, `pol_subject`, `pol_match`, `desk_rx`, `event_leans`, `politics_view`

## elections

`piquet/politics.py`, lines 642–1124. The general election's results from AP's public results files, the same ones news sites' maps read: every Senate, House and governor's race, its candidates, votes, share counted, calls and flips. The map's outlines are AP's too. Seats not up this cycle come from elections.json, as AP's maps list them.

- **Sends:** web requests
- **Sites:** interactives.apelections.org
- **Settings:** `elex`
- **Functions (33):** `elex_general`, `elex_date`, `elex_live`, `elex_file`, `elex_name`, `elex_party`, `elex_races`, `elex_cycle`, `elex_soon`, `elex_geo`, `elex_data`, `elex_state_name`, `elex_lead`, `elex_fill`, `elex_not_up`, `elex_totals`, `elex_layers`, `elex_frame`, `elex_svg`, `elex_legend`, `elex_call`, `elex_title`, `elex_table`, `elex_pick`, `elex_summary`, `elex_block`, `elex_when`, `elex_words`, `elex_names`, `elex_named`, `elex_find`, `elex_menu`, `elex_view`

## calendar

`piquet/politics.py`, lines 1125–1465. What is coming up, for the Politics, War Room and Groups pages: the dates in calendar.json (holidays, remembrances, anniversaries), elections from AP's US calendar and IFES ElectionGuide, rules taking effect and comment deadlines from the Federal Register, the UN's international days, and dates the news names for a summit, a vote, a hearing or a deadline. Read once a day, with the official pull.

- **Sends:** web requests
- **Sites:** electionguide.org, federalregister.gov, un.org
- **Settings:** `cal_live`, `cal_un`
- **Functions (14):** `cal_known`, `cal_countries`, `cal_file`, `cal_rule`, `cal_ordinal`, `cal_fixed`, `cal_cycle`, `cal_soon`, `eg_inst`, `cal_country`, `cal_cue`, `cal_news`, `cal_view`, `cal_block`

## deployments

`piquet/military.py`, lines 15–1929. Where forces are, for the War Room: U.S. personnel abroad by assigned duty station (DMDC, quarterly), U.S. carriers and amphibious ships (USNI News Fleet Tracker, weekly), and estimates the news gives for anyone else: troops, fighters, mercenaries, carriers, aircraft. Estimates are what a report said, each with its report; official counts are shown as published.

- **Sends:** web requests
- **Sites:** api.psdata.un.org, dwp.dmdc.osd.mil, nato.int, news.usni.org, peacekeeping.un.org
- **Settings:** `dep_news`, `dep_off`
- **Functions (85):** `dep_file`, `xlsx_rows`, `country_name`, `dep_country_terms`, `country_region`, `dep_point`, `dep_shape_point`, `dmdc_read`, `dmdc_totals`, `own_forces`, `region_forces`, `usni_read`, `un_read`, `nato_read`, `un_cycle`, `dep_cycle`, `dep_rx`, `dep_groups_rx`, `dep_town`, `dep_where`, `dep_force`, `dep_sentences`, `dep_bodies`, `dep_old`, `dep_from_sentence`, `dep_proof`, `dep_still_reads`, `dep_news_scan`, `dep_news_key`, `dep_news_old_key`, `dep_news_unkeyed`, `dep_news_rekey`, `dep_news`, `dep_official`, `dep_all`, `presence_covered`, `presence_places`, `dep_crew_class`, `dep_crews`, `dep_filter` …

## conflict assessments

`piquet/military.py`, lines 1930–2203. How the Council on Foreign Relations' Global Conflict Tracker rates each conflict: worsening, unchanging, improving or developing, and its impact on U.S. interests, shown on the War Room theater it matches with a link to CFR's page. Read once a week with the official pull. DEFCON Level's map cites this tracker, ACLED (an account is needed) and UCDP (a token is needed); its own readiness level is its estimate, so Piquet links to it as a lead and shows none of its figures.

- **Sends:** web requests
- **Sites:** cfr.org, defconlevel.com, ucdp.uu.se, ucdpapi.pcr.uu.se
- **Settings:** `cfr`, `ucdp`
- **Functions (13):** `cfr_read`, `cfr_match`, `cfr_cycle`, `ucdp_next`, `ucdp_prev`, `ucdp_get`, `ucdp_codes`, `ucdp_event`, `ucdp_read`, `ucdp_month`, `ucdp_cycle`, `ucdp_theater`, `ucdp_line`

## combatant commands

`piquet/military.py`, lines 2204–3052. The world as the U.S. military divides it: six commands with an area (commands.json, after the Unified Command Plan map) and five without one. Each area command gathers the War Room theaters inside it, the deployments in its countries and waters, dates ahead there and the groups active there, from what Piquet already holds. The reader's edits (a country moved, waters added, a name) live in Piquet's settings and are laid over the file, so an update to commands.json never undoes them.

- **Sends:** web requests
- **Sites:** api.dvidshub.net, armed-services.senate.gov, armedservices.house.gov, query.wikidata.org
- **Settings:** `com_live`, `commands_local`, `dep_off`, `posture`
- **Functions (48):** `com_file`, `com_key`, `commands_all`, `com_index`, `com_drop`, `command_of`, `commands_of_theater`, `com_rows`, `dep_wars`, `dep_reported`, `dep_line_srcs`, `dep_post_srcs`, `com_forces`, `com_countries`, `com_svg`, `com_theaters`, `com_groups`, `commands_view`, `_commands_view_raw`, `command_view`, `com_dvids`, `com_thumb`, `com_keep_pics`, `com_ts`, `com_feed`, `com_wikidata`, `com_wd_pick`, `com_estimate`, `com_live`, `commands_cycle`, `posture_list`, `posture_command`, `posture_read`, `posture_cycle`, `posture_for`, `com_terms`, `_com_rows`, `com_news`, `com_leader`, `com_said` …

## The Wire (S2 Underground)

`piquet/spoken.py`, lines 16–330.

- **Sends:** web requests
- **Sites:** t.me, youtube.com
- **Settings:** `intel_updates`, `tg_wire_done`, `wire`, `wire_done`, `wire_hash`, `yt_done`, `yt_seen2`
- **Functions (11):** `wire_names`, `wire_urls`, `parse_wire`, `store_wire`, `fetch_bib`, `wire_obsidian`, `wire_telegram`, `wire_youtube`, `store_intel_update`, `intel_updates`, `wire_cycle`

## shows (spoken news)

`piquet/spoken.py`, lines 331–1228. Podcasts and YouTube channels the reader follows, turned into articles. YouTube's caption files answer empty without a token only its own player can mint, so the words come from the show's public podcast audio, read by a local speech engine, or from a transcript the reader pastes.

- **Sends:** Chrome page loads, web requests
- **Sites:** itunes.apple.com, nexus-s2underground.hub.arcgis.com, publish.obsidian.md, t.me, youtube.com
- **Settings:** `browser`, `channel_state`, `channels`, `channels_on`, `show_audio`, `show_eps`, `show_slots`, `show_state`, `show_tabs`, `shows`, `wire`
- **Functions (51):** `show_id`, `show_list`, `show_tool`, `speech_engine`, `show_seconds`, `show_clock`, `show_episodes`, `show_panel`, `show_read`, `show_tab`, `show_videos`, `podcast_key`, `podcast_lookup`, `show_resolve`, `show_wanted`, `show_times`, `show_every`, `show_due`, `show_cycle`, `channels_on`, `channel_list`, `channel_items`, `channel_article`, `channels_cycle`, `channels_view`, `channels_save`, `show_update`, `show_download`, `show_audio_mb`, `show_spent`, `show_run`, `show_transcribe`, `show_pasted`, `show_sentences`, `show_cosine`, `show_cuts`, `show_headline`, `show_sections`, `show_link`, `radio_relevant` …

## radio

`piquet/spoken.py`, lines 1229–1526. Stations around the reader's AO, from the public Radio Browser directory. Radio is live, so it is listened to for a few minutes at the times the reader picks, when the station reads its news. Piquet reads the stream itself and counts each byte; decoding and speech happen after, with no network.

- **Sends:** web requests
- **Sites:** all.api.radio-browser.info, radio-browser.info
- **Settings:** `radio`, `radio_found`, `radio_log`, `radio_slots`, `show_eps`
- **Functions (18):** `radio_cfg`, `radio_freq`, `radio_rows`, `radio_find`, `radio_log_add`, `radio_kbps`, `radio_bytes`, `radio_listens`, `radio_month_mb`, `radio_used`, `radio_block`, `radio_read`, `radio_test`, `radio_listen`, `radio_due`, `radio_worker`, `radio_save`, `radio_view`

## analysis (local ML, no AI)

`piquet/analysis.py`, lines 19–1010.

- **Settings:** `analysis_window_hours`, `category_bonus`, `cluster_threshold`, `heavy_sources`, `levels`, `title_only_threshold`, `topic_runs`, `xref_min_weight`
- **Functions (35):** `tokens`, `compile_terms`, `cat_terms`, `_ci`, `_ci_get`, `_alt`, `name_keys`, `name_scan`, `geo_aliases_set`, `t1_why`, `t1_terms`, `entities`, `countries_in`, `fig_sentences`, `cas_count`, `fig_norm`, `fig_key`, `fig_text`, `figures`, `magnitude`, `casualty_max`, `cosine_cluster`, `doc_features`, `norm_title`, `vec_cos`, `new_cluster`, `prune_strays`, `merge_same_headline`, `merge_same_cve`, `cluster_reports`, `doc_dossiers`, `analyze`, `spark`, `index_picture`, `crossref`

## profile (tailoring to the reader)

`piquet/analysis.py`, lines 1011–1173.

- **Settings:** `homefront_country`, `profile`
- **Functions (8):** `profile`, `profile_point`, `km`, `ao_places`, `ao_label`, `tailor_rx`, `state_named`, `tailor`

## the reader's priorities

`piquet/analysis.py`, lines 1174–1336. Settings, Priorities: how much each topic, each zone (HOMEFRONT is the reader's own area, CONUS the rest of the country, OCONUS everywhere else), each region and each of the reader's own words counts, or Off to keep it out of briefs, pushes and alerts. Precedence (Flash to Routine) is never changed. The rank only orders a brief, so its bottom line leads with what this reader ranks highest and a local Routine story never sits above a Flash abroad that outranks it.

- **Settings:** `homefront_country`
- **Functions (8):** `interest_rxs`, `rank_prefs`, `rank_clean`, `event_topics`, `event_zone`, `word_rx`, `word_hit`, `rank_event`

## hot topics

`piquet/analysis.py`, lines 1337–1420.

- **Settings:** `homefront_country`, `hot_hist`
- **Functions (1):** `hot_topics`

## War Room

`piquet/warroom.py`, lines 20–1116.

- **Sends:** web requests
- **Sites:** t.me, x.com
- **Settings:** `baseline:`, `theaters_local`, `war_stats`, `war_track_state`, `war_tracks`
- **Functions (47):** `theaters_all`, `load_theaters`, `war_head`, `lex_apply`, `mishap`, `war_room`, `bnum`, `battle_report`, `not_war_toll`, `baseline_facts`, `side_rxs`, `consensus`, `toll_names`, `toll_words`, `toll_near`, `toll_incidents`, `event_day`, `event_ts`, `toll_sum`, `toll_range`, `battle_record`, `battle_save`, `baseline_add`, `baseline`, `theater_clean`, `theater_save`, `theater_retire`, `theater_delete`, `head_in_theater`, `theater_baseline_crawl`, `battle_cap`, `battle_ev`, `battle_from`, `battle_belongs`, `battle_texts`, `battle_when`, `battle_totals`, `battle_lines`, `load_trackers`, `post_date` …

## groups (Nuclear 9, NATO, the UN and others)

`piquet/warroom.py`, lines 1117–1459. Listed in groups.json. An event joins a group when it names the group (its names or acronyms) or when it is in enough member countries and on the group's subject, so NATO is its members' military news, not every story from the United States.

- **Sends:** web requests
- **Sites:** cdn.jsdelivr.net
- **Settings:** `card_pins`, `group_badges`, `groups_custom`
- **Functions (17):** `flag_svg`, `flags_prefetch`, `flag_uri`, `group_badge`, `groups_custom`, `group_save`, `group_delete`, `load_groups`, `event_groups`, `group_summary`, `watched_groups`, `groups_view`, `group_events`, `groups_snapshot`, `card_pins`, `pin_order`, `pin_set`

## theater maps

`piquet/warroom.py`, lines 1460–4277.

- **Sends:** web requests
- **Sites:** adds-faa.opendata.arcgis.com, arcgis.com, archive.org, atf.gov, data.gdeltproject.org, dea.gov, ecfr.gov, fas.usda.gov, fbi.gov, firms.modaps.eosdis.nasa.gov, ice.gov, ncis.navy.mil, peacecorps.gov, services6.arcgis.com, ucdp.uu.se, understandingwar.org, usembassy.gov, web.archive.org
- **Settings:** `adiz`, `adiz_wb`, `firms`, `incbf`, `isw`, `plugins`, `ucdp`
- **Functions (112):** `map_section_box`, `conflicts_extra`, `in_box`, `incident_kind`, `campaign_seasons`, `season_label`, `theater_season`, `theater_box`, `cities`, `city_match`, `city_in_name`, `city_marks`, `incident_unreal`, `incident_ok`, `incident_place`, `incidents_record`, `ucdp_incident_text`, `ucdp_incidents`, `ucdp_match`, `incidents_for`, `cameo_kind`, `url_title`, `incbf_theaters`, `incbf_state`, `incbf_own_start`, `incbf_plan`, `incbf_query`, `incbf_search`, `incbf_events`, `incbf_day`, `incbf_view`, `incbf_left`, `incbf_start`, `isw_simplify`, `isw_read`, `isw_cycle`, `isw_data`, `adiz_zones`, `adiz_alt_words`, `adiz_alt` …

## S2 Underground CIP (ArcGIS)

`piquet/cip.py`, lines 20–1009.

- **Sends:** web requests
- **Sites:** api.weather.gov, arcgis.com, cisa.gov, nexus-s2underground.hub.arcgis.com, nvd.nist.gov, ornl.opendatasoft.com, raw.githubusercontent.com, services.nvd.nist.gov, tfr.faa.gov
- **Settings:** `cip`, `cip_layers`, `cip_meta`, `cve_since`
- **Functions (37):** `arc_json`, `cip_layers`, `_centroid`, `_shape`, `place_of`, `cip_layer`, `cip_cycle`, `cip_data`, `cip_view`, `county_points`, `states_near`, `iso_ts`, `official_item`, `nws_items`, `tfr_dt`, `tfr_items`, `power_items`, `kev_refresh`, `official_cycle`, `official_save`, `official_data`, `cip_items`, `kev_snapshot`, `nvd_score`, `nvd_product`, `cve_article`, `nvd_critical`, `cve_pull`, `core_crawl`, `_rings`, `geo_layer`, `event_point`, `theater_of`, `map_event`, `is_sports`, `cip_map`, `track_event`

## Map layers: ArcGIS layers the reader adds

`piquet/cip.py`, lines 1010–1651.

- **Sends:** pushes to phones (ntfy), web requests
- **Sites:** arcgis.com
- **Settings:** `s2_catalog`, `shift`, `shift_looked`
- **Functions (27):** `ml_list`, `ml_save`, `s2_catalog`, `_service_layers`, `ml_resolve`, `ml_count`, `ml_estimate_mb`, `ml_add`, `ml_edit`, `arc_color`, `arc_style`, `ml_pull`, `_kml_color`, `kml_bytes`, `kml_parse`, `kml_source`, `kml_pull`, `kml_import`, `ml_run`, `ml_cycle`, `ml_data`, `shift_marks`, `shift_view`, `shift_mark`, `shift_looked`, `shift_handover_html`, `shift_handover`

## opt-in modules

`piquet/pages.py`, lines 21–859.

- **Sends:** Chrome page loads, web requests
- **Sites:** ammoseek.com, api.aladhan.com, api.bls.gov, bible-api.com, gasprices.aaa.com, hebcal.com, sefaria.org
- **Settings:** `faithday:`, `modules`, `prices`, `prices_every_hours`, `sc:`, `simplycyber_time`, `topic_runs`, `traffic:`, `traffic_every_minutes`, `user_agent`
- **Functions (36):** `module_def`, `enabled_modules`, `module_topics`, `module_tags`, `local_terms`, `modules_cycle`, `interest_cycle`, `focus_jobs`, `_feed_blocks`, `_feed_link`, `today_rss`, `today_usccb`, `dra_psalm`, `dra_ref`, `dra_get`, `dra_passage`, `today_hebcal`, `today_sefaria`, `today_hijri`, `today_rss_day`, `faith_today`, `focus_cycle`, `per_month_runs`, `focus_estimate`, `interest_view`, `interest_save`, `is_official`, `module_view`, `module_view_build`, `card`, `post_json`, `_money`, `prices_cycle`, `ibi_rows`, `_ms`, `traffic_cycle`

## your AO

`piquet/pages.py`, lines 860–1240. Local outlets rarely reach the core list, and their stories rarely reach a second outlet. A news search lists the local TV stations, papers and public radio covering the reader's city, state and AO places: headline, outlet, time and link. The reader's statehouse newsroom is read too. Every AO event goes in the brief's AO section, whatever the bar. The search is Bing News: Google News's robots.txt refuses its feeds (/rss), and Google's terms bar automated reads against robots.txt. Bing's feed is not refused (personal, non-commercial use).

- **Sends:** web requests
- **Sites:** bing.com, uscc.gov
- **Settings:** `uscc_research`
- **Functions (16):** `ao_queries`, `_day_ts`, `gnews_items`, `bing_queries`, `gnews_resolve`, `bing_items`, `official_file`, `official_for`, `official_view`, `budget_for`, `uscc_parse`, `uscc_research`, `uscc_for`, `analysis_search`, `ao_cycle`, `ao_hazards`

## article pictures: each event's picture

`piquet/reports.py`, lines 22–130. Picking and keeping each event's picture. Fetching, sizing and redrawing pictures are in piquet/core.py.

- **Sends:** web requests
- **Functions (3):** `image_data`, `event_image`, `pic_for`

## purge

`piquet/reports.py`, lines 131–568.

- **Settings:** `cap_purge`, `fp_max_mb`, `last_purge`, `max_data_mb`, `retention_days`
- **Functions (25):** `dir_size`, `disk_mb`, `db_files_size`, `storage`, `as_int`, `keep_days`, `purge`, `fp_bytes`, `stars_tables`, `size_cap`, `fp_cap`, `star_set`, `stars_of`, `star_urls`, `stars_view`, `_files_under`, `_newest`, `_rm`, `purge_units`, `_sql`, `starred_bytes`, `cap_purge`, `fp_cap_purge`, `capped_size`, `purge_cycle`

## reports (save and export)

`piquet/reports.py`, lines 569–700.

- **Functions (3):** `build_report`, `report_text`, `report_html`

## QR codes (for subscribing a phone)

`piquet/notify.py`, lines 23–236.

- **Sites:** w3.org
- **Functions (5):** `_gf_mul`, `_rs_ec`, `qr_matrix`, `qr_svg`, `qr_terminal`

## notifications (email, push, text)

`piquet/notify.py`, lines 237–4208.

- **Sends:** pushes to phones (ntfy), email, Chrome page loads, web requests
- **Sites:** apps.apple.com, f-droid.org, ntfy.sh, play.google.com
- **Settings:** `alerted`, `alertheld:`, `alertlvl:`, `alertsent:`, `brief_delivery`, `brief_times`, `dossiers`, `focusbrief:`, `install_mark`, `install_moved`, `layout_piquet`, `layouts_saved`, `notes_seen`, `notify`, `notify_log`, `ok:`, `ownbrief:`, `port`, `public_url`, `push_header_bluf`, `push_icon`, `push_sent`, `push_times`, `req_seen`, `req_since_ts`, `req_times`, `req_use`, `tear_sent:`, `topics_issued`, `tripsent:`
- **Functions (196):** `req_stamps`, `brief_times`, `brief_slot`, `brief_id`, `valid_hhmm`, `notify_cfg`, `send_email`, `_send_email`, `logo_file`, `lan_url`, `push_icon`, `_rotl8`, `_xt`, `_aes_sbox`, `_aes_keys`, `_aes_block`, `seal`, `cipher_of`, `cipher_fp`, `shift_text`, `rail_fence`, `vigenere`, `seal_num`, `seal_block`, `openssl_line`, `since_midnight`, `push_counts`, `no_emoji`, `limits_line`, `ntfy_publish`, `ntfy_limits`, `size_mb`, `topic_in_use`, `new_topic`, `install_mark`, `install_check`, `topics_held`, `install_resolve`, `clean_tear`, `tear_items` …

## data use

`piquet/settings.py`, lines 25–1160.

- **Sends:** pushes to phones (ntfy), Chrome page loads, web requests
- **Sites:** apps.apple.com, cloudflare.com, data.gdeltproject.org, f-droid.org, play.google.com
- **Settings:** `access_hash`, `access_key`, `brief_reads`, `browser`, `browser_log`, `bw_warned`, `cip`, `crawl_every_minutes`, `default_mode`, `display`, `health`, `host`, `max_articles_per_source`, `modules_every_minutes`, `setup_optout`, `shows`, `sleep_at`, `sleep_lock`, `storage_at`, `storage_days`, `tier2_every_hours`, `topic_every_minutes`, `usage`, `usage_days`, `usage_feat`, `usage_kinds`, `usage_runs`, `wire`
- **Functions (54):** `usage_cfg`, `usage_clean`, `usage_mode`, `home_region`, `in_scope`, `chrome_theme`, `chrome_picked`, `needs_chrome`, `chrome_site_mb`, `crawl_runs_month`, `chrome_view`, `chrome_need`, `sched_every`, `note_brief_read`, `pull_briefs`, `pull_briefs_view`, `pull_slots`, `task_due`, `store_day`, `where_save`, `usage_about`, `usage_where`, `usage_history`, `add_day`, `record_run`, `sample_net`, `add_kinds`, `cycle_start`, `next_cycle`, `month_used`, `budget_state`, `over_budget`, `display_get`, `display_save`, `sleep_need_key`, `sleep_locked`, `sleep_mark`, `wake_try`, `marks_css`, `budget_blocks` …

## Settings: Words, Scoring, GDELT

`piquet/settings.py`, lines 1161–1456. The word lists and the numbers that score and pace, set from the page. Words go to data/lexicon.local.json and numbers to config.local.json; both are the reader's and survive updates.

- **Settings:** `category_bonus`, `event_fetch_max`, `levels`, `usage_days`, `usage_kinds`, `usage_runs`
- **Functions (9):** `cfg_path_get`, `lexicon_view`, `lexicon_save`, `tune_view`, `tune_save`, `usage_view`, `_usage_view_raw`, `event_payload`, `event_check`

## briefs

`piquet/briefs.py`, lines 27–6067.

- **Sends:** pushes to phones (ntfy), Chrome page loads, web requests
- **Sites:** is.gd, nvd.nist.gov, tinyurl.com, w3.org
- **Settings:** `ao_items`, `bluf_items`, `brief_min_sources`, `browser`, `fail:`, `health`, `newswatch`, `ok:`, `people`, `region_items`, `short_links`, `social_posts`, `task:`, `ucdp`
- **Functions (137):** `fmt_local`, `dtg`, `make_brief`, `analysis_recent`, `head_words`, `match_prev`, `brief_changes`, `changes_line`, `news_down`, `news_watch`, `last_prebrief_start`, `brief_health`, `show_once`, `unique_members`, `first_sentence`, `read_url`, `posted_at`, `first_by`, `when_text`, `age_text`, `ages_text`, `stamp`, `gist_clean`, `gist`, `outlets_text`, `tidy_url`, `md_link`, `short_url`, `snapshot`, `sig_snapshot`, `brief_sig`, `war_snapshot`, `ec_brief_line`, `cip_snapshot`, `text_box_css`, `clean_type`, `clean_fsz`, `clean_pal`, `clean_theme`, `font_face` …

## the Brief display

`piquet/briefs.py`, lines 6068–6094. A screen that shows the brief: the newest brief's pages in turn, refreshed when a new one is built, and a crawl along the bottom of the headlines at Priority and above, newest added as they come in. The pages are built once a brief (BRIEFSHOW cache); the screen asks every minute with the brief it has.

- **Functions (1):** `briefshow_view`

## the Display

`piquet/briefs.py`, lines 6095–6190. What a screen on a wall shows (#briefshow, the Display): the newest brief as slides of whole stories (each its headline and one line), its bottom line, the CIP map, the War Room's theaters, the dates ahead and danger near you, with the same crawl of headlines. Built once a brief (DISPLAY cache); the danger list and the dates are read fresh each time.

- **Functions (3):** `display_line`, `display_brief`, `display_view`

## handoff reports (weekly and monthly)

`piquet/editions.py`, lines 27–1025.

- **Sends:** pushes to phones (ntfy), Chrome page loads
- **Settings:** `handoff_time`, `handoff_wh`, `themes_saved`
- **Functions (35):** `handoff_time`, `handoff_slot`, `handoff_period`, `fold_event`, `_slim_event`, `build_handoff`, `handoff_text`, `handoff_cycle`, `handoff_mag_layout`, `handoff_mag_pdf`, `handoff_pack`, `handoff_pack_wh`, `handoff_wormhole`, `handoff_wh_text`, `handoff_lead`, `handoff_cap`, `handoff_parts`, `handoff_send_one`, `handoff_enc_send`, `handoff_prose_weekly`, `prose_pdf_send`, `war_prose_ids`, `war_prose_pdf`, `sched_slot`, `sched_send`, `sched_cycle`, `send_handoff_to`, `handoff_short`, `notify_handoff`, `fig_url`, `handoff_once`, `handoff_wire`, `handoff_extras`, `handoff_doc`, `studio_post`

## publications

`piquet/editions.py`, lines 1026–1357. A publication stands on its own: a custom issue, a short intel update, or a handoff set by hand, each made in editorial mode from a brief or a handoff, kept here, and sent or posted when its editor says so.

- **Sends:** pushes to phones (ntfy), Chrome page loads
- **Settings:** `pubs`
- **Functions (26):** `pubs`, `pub_seed`, `clean_pub`, `clean_pub_cache`, `pub_cache_path`, `pub_cache_get`, `pub_cache_source_at`, `pub_cache_due`, `pub_layout_sig`, `pub_cache_build`, `pub_pdf`, `pub_cache_drop`, `pub_cache_cycle`, `pub_cache_public`, `pub_for_dossier`, `pub_attach`, `pub_save`, `_pub_back`, `_layout_back`, `_pub_get`, `pub_doc`, `pub_brief`, `pub_catalog`, `pub_file`, `pub_send`, `post_text`

## Wormhole (a magazine online for 24 hours)

`piquet/editions.py`, lines 1358–1697.

- **Sends:** pushes to phones (ntfy), Chrome page loads, web requests
- **Sites:** wormhole.app
- **Settings:** `user_agent`
- **Functions (14):** `_aes128_tables`, `hkdf`, `ece_encrypt`, `ece_decrypt`, `bencode`, `wh_piece_length`, `wh_torrent`, `wh_size_mb`, `wh_call`, `wormhole_publish`, `qr_png`, `pub_wormhole`, `wormhole_start`, `wormhole_size`

## magazines

`piquet/editions.py`, lines 1698–2336.

- **Settings:** `mag_presets`, `themes_saved`
- **Functions (24):** `mag_day`, `mag_presets`, `mag_focus_ok`, `mag_theme_ok`, `mag_opts`, `mag_picks`, `mag_focus_resolve`, `mag_preset_save`, `mag_preset_delete`, `mag_options`, `mag_part`, `mag_plan_pages`, `mag_dense`, `mag_total`, `mag_end`, `mag_enc_pages`, `mag_owner_ref`, `mag_owner_pages`, `mag_gfx_page`, `magazine_plan`, `mag_stories`, `magazine_remake`, `mag_estimate`, `magazine_make`

## accounts for posting

`piquet/editions.py`, lines 2337–2508. Accounts the editor has linked, each with what its service needs. A post goes out only from the Post button, to the accounts ticked there. Secrets stay on this machine and never go back to the page.

- **Sends:** posts to linked accounts, Chrome page loads
- **Sites:** api.telegram.org, bsky.app, bsky.social
- **Settings:** `accounts`
- **Functions (12):** `accounts`, `accounts_public`, `account_save`, `multipart`, `social_call`, `post_mastodon`, `post_bluesky`, `post_telegram`, `post_discord`, `html_png`, `social_source`, `social_post`

## Simply Cyber Daily Cyber Threat Brief

`piquet/editions.py`, lines 2509–2666.

- **Sends:** web requests
- **Sites:** cyberthreatbrief.simplycyber.io, youtube.com
- **Settings:** `sc:`, `simplycyber_time`
- **Functions (7):** `sc_streams`, `sc_live_today`, `sc_notes`, `sc_match`, `build_sc`, `sc_text`, `sc_cycle`

## story traces

`piquet/traces.py`, lines 28–1702. A trace is a portfolio the reader starts on one story: every report of it Piquet can find, from the first to the latest, with each article's full text kept for good, re-read now and then to catch edits, the outlets each one cites, and where it was reported. It runs until the reader ends it or the story goes quiet for the days they set. Nothing is traced unless the reader asks.

- **Sends:** web requests
- **Sites:** web.archive.org
- **Settings:** `task:traces`
- **Functions (77):** `country_pt`, `trace_get`, `trace_put`, `trace_docs`, `trace_doc_put`, `trace_keys`, `trace_query`, `trace_when`, `trace_frame_clean`, `trace_spans`, `trace_in`, `trace_frame`, `trace_range`, `trace_frame_label`, `trace_plan`, `trace_suggest`, `trace_test`, `trace_estimate`, `reread_gap`, `doc_first`, `doc_changed`, `reread_due`, `reread_plan`, `reread_choices`, `reread_run_mb`, `tv_put`, `tv_list`, `tv_ensure_base`, `trace_from_url`, `trace_rebase`, `trace_start`, `trace_words_rx`, `trace_hit`, `outlet_names`, `cite_rx`, `citations`, `nav_strip`, `trace_text`, `trace_country`, `trace_subject` …

## article fingerprints

`piquet/fingerprints.py`, lines 33–1250. Each article entering the cache gets a fingerprint in data/fingerprints.db, a store apart from intel.db that the purge, the size cap, compaction and the clean sweep leave alone. Its key is the SHA-256 of its address, source and first-seen time; a re-read with changed text is a new version under the same key. It holds who and when (source, authors, times, address, the headline made plain), each sentence that carries a figure, a date, a quote or a name (made plain and hashed, its text kept), the figures with what they count, the dates, quotes and speakers, credits, names and themes, a MinHash likeness sketch in bands, and the picture's fingerprints. Never word counts or word frequencies, and filler sentences are left out. A headline-only article (GDELT, a feed) gets its key, who and when and headline; the rest is added when its text is read. Under the sentences, a layer of passages: winnowing (as plagiarism checkers do) keeps the smallest hash in each window of FP_WIN_W runs of FP_WIN_K content words, so any run of 13 content words two articles share (about one long sentence) gives them a shared hash, wherever it sits and whether or not it carries a figure or a name; each hash keeps the sentence it starts in, which says where in each article the borrowed passage is. Made from what Piquet already fetched, on a background queue, so a pull never waits and nothing downloads.

- **Functions (54):** `fp_db`, `fp_schema`, `fp_key`, `fp_hash`, `num_text`, `fp_tokens`, `fp_plain`, `fp_dates`, `fp_quotes`, `fp_names`, `fp_figures`, `fp_counts`, `fp_shingles`, `fp_minhash`, `fp_band_keys`, `fp_likeness`, `fp_sig_blob`, `fp_sig_load`, `fp_winnow`, `fp_win_blob`, `fp_win_load`, `fp_title_norm`, `fp_text`, `fp_themes`, `fp_picture`, `fingerprint`, `fp_write_keys`, `fp_add`, `fp_version`, `fp_levels`, `fp_site`, `fp_when`, `fp_shared`, `fp_match`, `fp_recheck`, `fp_matches_of`, `fp_get`, `fp_like`, `fp_search`, `fp_by_url` …

## same story

`piquet/fingerprints.py`, lines 1251–1327. Social, Shows, Radio and The Wire show one story once, with every post, point or report that tells it kept beneath: nothing is dropped, only gathered. Two items tell the same story when they link the same page, their headlines read the same made plain, or their headlines share most of their words (SAME_JACCARD of them, SAME_MIN_WORDS at least), within SAME_WINDOW of each other.

- **Functions (3):** `same_story`, `story_mark`, `events_by_url`

## profiles

`piquet/profiles.py`, lines 30–6092. A profile is what Piquet keeps about one person, company, group or agency the reader looks up: the details that tell it from others of the same name, a time frame, and what Piquet already holds that names it. (A dossier is something else: a subscription that sends briefs to a phone.) Plain rules only: word runs and word lists, no AI.

- **Sends:** pushes to phones (ntfy), Chrome page loads, web requests
- **Sites:** abuseipdb.com, account.proton.me, acleddata.com, api.abuseipdb.com, api.company-information.service.gov.uk, api.data.gov, api.dvidshub.net, api.gleif.org, api.open.fec.gov, api.opensanctions.org, api.sam.gov, api.us.socrata.com, api.usa.gov, api.usaspending.gov, apiprod.dol.gov, bioguide.congress.gov, bsky.app, cde.ucr.cjis.gov, consumerfinance.gov, courtlistener.com
- **Settings:** `free_keys`, `free_keys_test`, `port`, `svc_use`, `timeout`, `ucdp`, `user_agent`
- **Functions (314):** `entity_get`, `entity_put`, `frame_clean`, `frame_range`, `frame_label`, `_lines`, `entity_clean`, `entity_save`, `keep_clean`, `entity_names`, `entity_details`, `_near`, `entity_rule`, `entity_held`, `spans_merge`, `entity_gaps`, `spans_gaps`, `entity_windows`, `entity_plan`, `entity_local`, `entity_query`, `gdelt_range_url`, `gnews_range_q`, `entity_docs_put`, `entity_search`, `entity_not_them`, `not_them_marks`, `entity_keep_mb`, `entities_cycle`, `entity_push`, `entity_view`, `ent_job`, `ent_site`, `ent_posts_put`, `ent_posts`, `wd_account_url`, `ent_account`, `wd_links`, `site_social_links`, `own_find` …

## pop-outs

`piquet/profiles.py`, lines 6093–6657. A country, theater, command or event popped out into a window of its own over the page, to keep beside another one: the same tabs for each (Overview, Events, Articles, Forces, Incidents, Casualties, Data), filled from what Piquet holds. Downloads nothing.

- **Sends:** web requests
- **Sites:** ucdp.uu.se
- **Settings:** `gdelt`, `past_dmdc_list`, `past_scan`
- **Functions (24):** `pop_events`, `pop_lists`, `pop_forces`, `pop_incidents`, `pop_inc`, `pop_inside`, `pop_past`, `pop_held`, `popout`, `past_db`, `dep_hist_rows`, `dep_keep_official`, `past_scope`, `past_dmdc_files`, `past_months`, `past_plan`, `past_estimate`, `past_state`, `past_figs_for`, `past_save_figs`, `past_save_deps`, `past_headlines`, `past_start`, `past_stop`

## military balance: sources, names and kinds

`piquet/balance.py`, lines 37–202. SIPRI's spending file and arms register and the World Bank's personnel files; each source's country names to Piquet's; weapon descriptions to the kinds deliveries are counted by.

- **Sites:** api.worldbank.org, armstransfers.sipri.org, atbackend.sipri.org, data.worldbank.org, nato.int, oryxspioenkop.com, sipri.org, unroca.org
- **Settings:** `balance`
- **Functions (6):** `bal_step`, `bal_country`, `bal_kind`, `bal_db`, `bal_meta`, `_num`

## military balance: readers

`piquet/balance.py`, lines 203–421. Each file as SIPRI and the World Bank publish it, read into rows.

- **Functions (9):** `xlsx_sheets`, `milex_read`, `wb_read`, `at_read`, `oryx_read`, `oryx_aid_read`, `bal_save_given`, `bal_given`, `unroca_read`

## military balance: the store

`piquet/balance.py`, lines 422–460. Figures by country, year and measure; deals, and their deliveries by year.

- **Functions (3):** `bal_save_figs`, `bal_save_deals`, `bal_save_losses`

## military balance: reading it in

`piquet/balance.py`, lines 461–1225. The monthly round once filled, the first fill and its estimate, Stop and standby.

- **Sends:** web requests
- **Sites:** armyrecognition.com, correlatesofwar.org, fas.org, globalfirepower.com, militaryfactory.com, missilethreat.csis.org
- **Settings:** `bal_un_list`, `balance_run`
- **Functions (34):** `bal_keep`, `bal_file`, `gfp_read_page`, `gfp_index`, `gfp_refresh`, `csis_read_page`, `csis_refresh`, `csis_missiles`, `spec_file`, `spec_save`, `spec_code`, `spec_pick`, `spec_pick1`, `mf_index_read`, `_lines`, `mf_read`, `ar_index_read`, `ar_read`, `spec_plan`, `specs_lookup`, `cow_read`, `cow_refresh`, `fas_read`, `fas_refresh`, `bal_failed`, `bal_refresh`, `bal_due`, `bal_estimate`, `bal_month_mb`, `un_slug`, `bal_un_read`, `bal_state`, `bal_start`, `bal_stop`

## military balance: what the pages show

`piquet/balance.py`, lines 1226–1642. A country's figures, then or now; arms flowing into a set of countries; the sources line.

- **Functions (22):** `bal_proof`, `bal_series`, `bal_recent`, `bal_latest`, `bal_current`, `bal_personnel`, `bal_deals`, `bal_flow_total`, `bal_imports_named`, `bal_country_figs`, `bal_flows`, `bal_money`, `bal_rows`, `aid_rows`, `bal_losses`, `afr_file`, `afr_report`, `budget_file`, `budget_latest`, `budget_cite`, `nato_file`, `bal_nato_rows`

## holdings: what a country fields, copied by hand

`piquet/balance.py`, lines 1643–2514. holdings.json keeps published holdings tables (IISS's Military Balance figures as Demagog printed them, and more as they are copied), every value exactly as printed, every figure citing its source with the row and column to look at.

- **Sends:** Chrome page loads, web requests
- **Sites:** archive.org, web.archive.org
- **Settings:** `browser`, `forces_fetch`, `forces_found`, `forces_import`
- **Functions (40):** `holdings_file`, `hold_val`, `hold_text`, `hold_cite`, `hold_proof`, `hold_tables`, `hold_countries`, `hold_check`, `hold_age`, `hold_dated`, `hold_figure`, `forces_file`, `forces_day`, `forces_age`, `forces_cite`, `forces_nato`, `forces_figures`, `forces_figure`, `forces_check`, `forces_new_editions`, `forces_checks_due`, `forces_pipe_chrome`, `forces_archive_get`, `forces_fetch_list`, `forces_fetch`, `forces_pages`, `forces_num`, `forces_read`, `forces_link`, `forces_keep`, `forces_confirm`, `forces_import_text`, `forces_import_num`, `forces_candidates`, `forces_import`, `forces_source_id`, `forces_import_confirm`, `forces_fetch_start`, `forces_state`, `hold_rows`

## orders and deliveries, kept by hand

`piquet/balance.py`, lines 2515–2655. deliveries.json: each programme's order, what its sources say was delivered and when, every figure in the source's own words with a link; official sources first. A shipment with no count stays uncounted ("at least").

- **Functions (8):** `deliveries_file`, `dlv_programmes`, `dlv_days`, `dlv_cite`, `dlv_proof`, `_upto`, `dlv_status`, `dlv_rows`

## transfers states report through the OSCE, copied by hand

`piquet/balance.py`, lines 2656–2697.

- **Functions (3):** `transfers_file`, `tr_proof`, `tr_rows`

## arms a country gave Ukraine, as Oryx lists them

`piquet/balance.py`, lines 2698–2978.

- **Settings:** `bal_off`
- **Functions (14):** `given_rows`, `given_match`, `bal_reg_copy`, `bal_group_rows`, `bal_pop`, `hold_sources`, `bal_card`, `bal_scope_countries`, `bal_window`, `bal_off`, `bal_set_off`, `bal_scope`, `bal_pairs`, `bal_map_layer`

## military balance: on a printed page

`piquet/balance.py`, lines 2979–3115. An editorial's Military balance element: a theater's, command's or country's table, spending chart, arms flows map or Oryx losses. Every figure links to its official source (Piquet's kept copies are not on a published page).

- **Functions (4):** `bal_menu`, `bal_a`, `bal_chart_svg`, `bal_block`

## war costs: the price list

`piquet/balance.py`, lines 3116–3240. costs.json, kept by hand: what each item costs (a low and a high price, its year, official or estimate, its sources) and the words a report names it by. A cost is only ever worked out from an item listed there.

- **Functions (8):** `deflators_file`, `deflate_factor`, `costs_deflate`, `costs_file`, `cost_items`, `cost_match`, `cost_view`, `cost_deflator_cites`

## war costs: priced events

`piquet/balance.py`, lines 3241–3533. Each theater event's reports are read for priced items: a count, an item on the price list and what happened to it (lost, fired in an attack, fired in defence). The count is the one most reports agree on, as the running totals take theirs; the cost is that count times the item's low and high price, charged to the side that lost or fired it. Oryx's photo-confirmed losses are priced the same way, type by type. Kept as they are found, never aged out.

- **Settings:** `cost_oryx_unpriced`
- **Functions (12):** `cost_db`, `cost_point`, `cost_where`, `cost_side_country`, `cost_payer`, `cost_count`, `cost_reports`, `cost_record`, `cost_oryx`, `cost_totals`, `cost_damage`, `cost_troops`

## war costs: the Costs map layer

`piquet/balance.py`, lines 3534–3779. Each side's running total at its country with its flag (and the damage published for it), and where the money went: what attackers spent, at the launch point a report names or their country (not exact), and what it cost where it hit (equipment lost, interceptors fired), sized by the high estimate. A tap on a mark gives its figures and sources.

- **Functions (4):** `bal_short`, `cost_marks_in`, `cost_badge_spot`, `cost_map_layer`

## war costs: procurement and the running log

`piquet/balance.py`, lines 3780–3975. DSCA's notifications to Congress of proposed arms sales, as the Federal Register publishes them (the official text: buyer, total estimated value, funding, what, the date Congress was told), and the Department's announcements that name a country with an amount. With the priced events, published damage and Oryx's losses they make each theater's and command's running log, newest first, every entry with its link.

- **Sends:** web requests
- **Sites:** federalregister.gov, war.gov
- **Settings:** `proc_seen`
- **Functions (6):** `proc_db`, `_usd_m`, `proc_read`, `proc_refresh`, `annc_refresh`, `bal_log`

## war costs: aid promised against given

`piquet/balance.py`, lines 3976–4166. U.S. aid to every country by stage, from ForeignAssistance.gov's country file (requested in the President's budget, appropriated and planned, obligated, disbursed, by fiscal year), and every donor's aid to Ukraine, committed against allocated, by kind, from the Kiel Institute's Ukraine Support Tracker, with the U.S. acts it counts and their laws.

- **Sends:** web requests
- **Sites:** foreignassistance.gov, ifw-kiel.de, s3.amazonaws.com
- **Functions (9):** `bal_name`, `aid_db`, `fa_read`, `kiel_read`, `aid_refresh`, `fa_proof`, `aid_us`, `aid_kiel_view`, `bal_sources`

## counts: the War Room's Counts page

`piquet/balance.py`, lines 4167–4639. One country laid out like a Military Balance entry (personnel, land, artillery, air defence, air, sea, missiles, spending), or a theater's countries side by side. Every figure carries its numbered sources: the one it is taken from first (role "count"), then everything else that bears on it (another count, imports delivered, deliveries, losses, arms given away), so the page can show [1][2] and a bibliography for that figure alone. The count shown is a holdings table copied by hand, else the country's own report to the UN; imports delivered are never shown as a count.

- **Sites:** acleddata.com
- **Functions (21):** `cnt_cat_is`, `cnt_cite`, `cnt_given_cite`, `cnt_from_proof`, `cnt_hold_cite`, `cnt_dlv_cites`, `cnt_number`, `cnt_text`, `cnt_received`, `cnt_category`, `cnt_personnel`, `cnt_nuclear`, `cnt_afr`, `cnt_budget`, `cnt_analysts`, `cnt_spending`, `cnt_acled`, `cnt_type_shape`, `counts_country`, `counts_countries`, `counts_scope`

## strikes: S2's kinetic layers in full

`piquet/strikes.py`, lines 31–264.

- **Settings:** `s2_strike_layers`, `s2_strike_state`
- **Functions (10):** `strikes_db`, `s2_kind`, `s2_strike_layers`, `s2_strike_count`, `s2_strike_where`, `s2_strike_row`, `s2_labels`, `s2_strike_read`, `s2_strikes_cycle`, `s2_strikes_estimate`

## strikes: the ledger, one record per unique strike

`piquet/strikes.py`, lines 265–779. Every source's reports of strikes in a theater are matched to each other: the same theater, kinds that fit (a drone report and a missile report are two strikes; a "strike" of no kind fits either), within a day either way (overnight raids cross midnight and time zones) and within 25 km (75 km where a source names only a province). Each strike is matched to the nearest one already made, never along a chain, and holds at most one S2 record and one ACLED row (two of either at one place on one day are two strikes as their compilers logged them); news reports of it can be many. A news report placed only at a country joins a strike whose town it names, else is taken as a report of one already made that day (counted no more), else is a strike of its own placed at the country. A night's wave ("Russia launched 120 drones and 8 missiles overnight") is a salvo: its launched and downed figures as each source gives them (claims, never summed into strikes); the drone and missile strikes that night link to it.

- **Sites:** acleddata.com, ucdp.uu.se
- **Settings:** `ucdp`
- **Functions (24):** `strikes_tables`, `strike_fit`, `strike_ok`, `strike_offset`, `strike_day`, `strike_night`, `strike_side`, `strike_news_kinds`, `strike_obs_news`, `strike_side_country`, `strike_salvo_target`, `strike_obs_acled`, `strike_side_named`, `strike_obs_ucdp`, `strike_obs_s2`, `strike_match`, `strike_level`, `strike_salvos`, `strike_place_country`, `strike_src`, `strike_rebuild_theater`, `date_ord`, `strike_obs_official`, `strikes_rebuild`

## strikes: counts, salvos and the check between sources

`piquet/strikes.py`, lines 780–951.

- **Settings:** `strikes_built`
- **Functions (10):** `strike_row`, `strike_rows`, `strike_tally_counts`, `strike_buckets`, `strike_held`, `strike_check`, `strike_brief`, `salvo_rows`, `salvo_sums`, `strikes_view`

## strikes: official and research figures

`piquet/strikes.py`, lines 952–1342. The Ukrainian Air Force's daily launched and shot-down figures, compiled from its statements by Petro Ivaniuk as a Kaggle dataset (Massive Missile Attacks on Ukraine). Kaggle's API wants a free account's key; Piquet asks for the dataset's description once a day and downloads the daily file only when Kaggle says it changed. Each row is one attack and model, with its start and end time (Kyiv time); a night's rows add up to that night's official figures.

- **Sites:** kaggle.com
- **Settings:** `kaggle`, `strike_import`, `user_agent`
- **Functions (19):** `_kaggle_auth`, `_kaggle_send`, `kaggle_view`, `kaggle_test`, `off_time`, `off_kind`, `off_num`, `kaggle_rows`, `off_store`, `kaggle_cycle`, `strike_official_status`, `kaggle_estimate`, `tally_num`, `tally_candidates`, `strike_import`, `strike_import_confirm`, `strike_tally_delete`, `strike_tallies_view`, `strike_import_state`

## strikes: on Counts, on the maps, and the ledger's own check

`piquet/strikes.py`, lines 1343–1580.

- **Sites:** acleddata.com, nexus-s2underground.hub.arcgis.com, ucdp.uu.se
- **Settings:** `s2_strike_layers`, `s2_strike_state`
- **Functions (9):** `strike_cites`, `strike_counts_country`, `strikes_layer`, `strike_map_kind`, `salvo_launched`, `strike_audit`, `strikes_cycle`, `strikes_mb`, `s2_strikes_status`

## ground each week (ISW)

`piquet/signals.py`, lines 36–251. ISW and AEI's Critical Threats Project's assessed Russian-held ground, read once a day (piquet/warroom.py), kept copy by copy as a grid of cells TERR_STEP degrees across (about 0.8 km² at the front), so each copy can be set against the one before with no geometry library. Russian ground is ISW's Assessed Russian-Controlled Terrain, what Russia held before 24 February 2022 and its Assessed Russian Advances (ISW's own weekly figures count advances too; control is redrawn only now and then, advances daily). Gained is ground added to it since the copy before, lost is ground taken off it (a move on the ground or a reassessment), with the net, by copy and by week, the ground held and advanced into apart, and a map layer shading only what changed. ISW's map has no dates of its own, so the record starts with the first copy kept.

- **Sites:** understandingwar.org
- **Functions (11):** `terr_db`, `terr_ring_area`, `terr_fill`, `terr_km2`, `terr_pack`, `terr_unpack`, `terr_record`, `terr_seed`, `terr_view`, `terr_change`, `terr_layer`

## PLA activity around Taiwan and Japan

`piquet/signals.py`, lines 252–485. Taiwan's Ministry of National Defense posts a report each morning of the PLA aircraft, navy ships and official ships detected around Taiwan in the 24 hours to 6 a.m., how many aircraft crossed the median line and entered which parts of its ADIZ, and balloons, with a track map. Japan's Joint Staff lists each release on Chinese and Russian aircraft and ships near Japan (their types and route are in its title; the release itself is a PDF with a map). Both are read once a day with the official feeds: Japan's press index (about 95 KB, every release since it began). Taiwan's site refuses automated reads (robots.txt: Disallow /, checked 2026-11-29), so its reports come only from pages the reader saves in a browser and imports (pla_import); its figures may be reused with credit (OGDL-Taiwan 1.0). Figures are the governments' own; Japan's titles are put into English from Piquet's word list, the Japanese kept.

- **Sends:** web requests
- **Sites:** mnd.gov.tw, mod.go.jp
- **Settings:** `pla`, `pla_fill`
- **Functions (16):** `pla_db`, `mnd_text`, `mnd_num`, `mnd_read`, `mnd_save`, `js_title`, `js_words`, `js_read`, `pla_cycle`, `pla_fill_plan`, `pla_estimate`, `pla_saved_url`, `pla_import`, `pla_fill_start`, `pla_fill_state`, `pla_view`

## military aircraft (adsb.lol)

`piquet/signals.py`, lines 486–680. adsb.lol's open API (data under the Open Database License) lists the military aircraft its volunteers' receivers hear, worldwide, in one small reply (about 10 KB compressed). Off until the reader picks how often to read it (every 5, 15, 30 or 60 minutes, its monthly data shown first). Each read keeps the aircraft with a position, 7 days, so each theater shows those seen inside its frame over the last day by role (tankers, surveillance, transports, fighters, helicopters), its map their last positions and the tracks of tankers and surveillance aircraft, and its Last 24h how many it saw. Only aircraft that broadcast are heard: most military aircraft over a war zone do not, so none seen is not none there.

- **Sends:** web requests
- **Sites:** adsb.lol, api.adsb.lol, globe.adsb.lol
- **Settings:** `air`, `air_state`
- **Functions (12):** `air_db`, `air_every`, `air_set`, `air_kb`, `air_month_mb`, `air_rows`, `air_cycle`, `air_status`, `air_seen`, `air_view`, `air_track`, `air_layer`

## internet outages (IODA)

`piquet/signals.py`, lines 681–842. Georgia Tech's Internet Outage Detection and Analysis (IODA) watches each country's and region's internet four ways (the routes its networks announce, active probing, a network telescope and Google's traffic) and lists the outages it detects. Read every IODA_EVERY hours: the country and region outages of the last IODA_DAYS days (about 15 KB), and once a month its list of regions to tell which country each is in (about 90 KB). Kept 30 days. Each outage shows on its country's and theater's pages, as an incident in the pop-outs, as a map layer, and in the theater's Last 24h. IODA's data is its own (copyright Georgia Tech Research Corporation): outages are shown with its name and links to its pages.

- **Sends:** web requests
- **Sites:** api.ioda.inetintel.cc.gatech.edu, ioda.inetintel.cc.gatech.edu
- **Settings:** `ioda`, `ioda_regions`
- **Functions (9):** `ioda_db`, `ioda_cc_name`, `ioda_regions`, `ioda_rows`, `ioda_cycle`, `ioda_events`, `ioda_view`, `ioda_incidents`, `ioda_layer`

## travel advisories (State Department)

`piquet/signals.py`, lines 843–953. The State Department's travel advisories, every country's level (1 exercise normal precautions, 2 increased caution, 3 reconsider travel, 4 do not travel), the risks it names and when it was last updated, from its own open feed (cadataapi.state.gov, about 100 KB, read once a day with the official feeds). A level that changes is kept with its date, so a raised level is told as a change; an ordered or authorized departure of U.S. staff, or an embassy's suspended operations, is picked out in the advisory's own words. On the country pop-outs, each theater, the War Room's list of changes, and the theater's Last 24h.

- **Sends:** web requests
- **Sites:** cadataapi.state.gov, travel.state.gov
- **Settings:** `adv`
- **Functions (7):** `adv_db`, `adv_text`, `adv_read`, `adv_cycle`, `adv_for`, `adv_view`, `adv_changes`

## key actors

`piquet/signals.py`, lines 954–1129. Who is in each theater, each with where it comes from, the most authoritative first. UCDP/PRIO's Armed Conflict Dataset (Uppsala University and PRIO, CC BY 4.0): each armed conflict in the theater's countries in its latest year, its primary parties on each side and the states that took part in support, linked to UCDP's page for the conflict; read only when UCDP publishes a new version (about 50 KB). U.S. designations: the State Department's list of Foreign Terrorist Organizations, matched to the theater's sides and UCDP's parties, from the Internet Archive's copy (state.gov refuses automated reads), with the copy's date and how long before today it was made. Sides: the theater's own sides (Manage theaters) with how many of its events in the last 30 days name each, linked to the newest report naming it. Wikidata (community-edited, CC0): the participants on the conflict's own items. CFR: its Global Conflict Tracker has a Key Actors section of its own; its terms do not allow showing its text in another's product, so Piquet links to it. Read once a week with the official feeds.

- **Sends:** web requests
- **Sites:** query.wikidata.org, state.gov, ucdp.uu.se, wikidata.org
- **Settings:** `actors_at`, `actors_wd`, `fto`, `ucdp_acd`
- **Functions (6):** `actors_cycle`, `acd_refresh`, `fto_refresh`, `fto_key`, `fto_match`, `actors_view`

## UN Security Council

`piquet/signals.py`, lines 1130–1522. The Security Council's meetings, what each decided (resolutions adopted, presidential statements, drafts vetoed or not adopted, with the vote) and every veto since 1946, from the UN Dag Hammarskjöld Library's own tables (the year's meetings, about 0.3 MB, read once a day; the veto list, about 0.2 MB, once a week), and each member's vote on each resolution from the UN Digital Library's voting records (about 0.2 MB a day; they come a week or two after the vote). A meeting is put on the theaters whose countries its topic, or its resolution's title, names, with the UN's own spellings and its missions' names (UNIFIL for Lebanon). On the UN group, each theater and command, and in Last 24h. A topic that names no place ("The situation in the Middle East", where Yemen, Syria and Iran all fall) is read from the meeting record's subjects in the Digital Library (YEMEN, Houthis), which come a week or so after the meeting; until then the meeting is "subject not yet listed" for the theaters its heading may cover, never counted as none. The Digital Library is read only through its OAI-PMH feed (/oai2d): its robots forbid /search and its terms forbid other automated downloads. The feed serves its sanctions records only (about 80 a month: sanctions meetings, their resolutions and voting records), so other meetings keep the meetings table's yes-no-abstain count, and a broad heading the feed never lists is "subject not listed by the Library" after UNSC_SUBJ_DAYS, never counted as none.

- **Sends:** web requests
- **Sites:** digitallibrary.un.org, docs.un.org, loc.gov, research.un.org, ydsftksff8.execute-api.us-east-1.amazonaws.com
- **Settings:** `unsc`
- **Functions (21):** `unsc_db`, `unsc_txt`, `unsc_date`, `unsc_sym`, `unsc_country`, `unsc_outcomes`, `unsc_meet_read`, `unsc_veto_read`, `unsc_votes_read`, `unsc_subjects_read`, `unsc_oai_page`, `unsc_oai`, `unsc_resolve`, `unsc_hand`, `unsc_broad`, `unsc_cycle`, `unsc_places_rx`, `unsc_places`, `unsc_meetings`, `unsc_vetoes`, `unsc_view`

## displacement and food crisis (UNHCR, IPC)

`piquet/signals.py`, lines 1523–1722. UNHCR's refugee statistics (CC BY 4.0) from its open API: for each country, the refugees, asylum seekers and others from it, the internally displaced in it and those who went home, and the refugees and asylum seekers it hosts, at the end of the newest year UNHCR has published, with the year before beside it. IPC's newest national analyses (public domain, as published on HDX by the IPC): the people in each phase of acute food insecurity, 3 (crisis) or worse and 5 (catastrophe), for the current period and each projection, with the date of the analysis. Both read once a week with the official feeds, about 0.3 MB in all. On each theater and command, and in a country's pop-out.

- **Sends:** web requests
- **Sites:** api.unhcr.org, data.humdata.org, ipcinfo.org, unhcr.org
- **Settings:** `hum`
- **Functions (9):** `hum_db`, `hum_int`, `hum_name`, `hum_read`, `ipc_read`, `hum_cycle`, `hum_for`, `hum_view`, `hum_lines`

## place names (GeoNames)

`piquet/signals.py`, lines 1723–2011. GeoNames' towns of 1,000 people or more (cities1000, CC BY 4.0), each with every other name GeoNames knows for it, in any spelling or script ("Kiev", "Kharkov", "Харків", "El Fasher", "Al-Fashir"). Downloaded once, on approval (about 11 MB), and the file kept, so a change of theaters sorts it again without downloading anything. Kept from it: every town in the theaters' countries, and every town of GEO_WORLD_POP or more elsewhere. An incident is placed at a town it names in any of its names, among those inside the theater's frame and in a country it or the theater names, as with cities.json; and a story names a theater's country when it names one of that country's towns of GEO_STORY_POP or more by another name, when that name is no other place's.

- **Sends:** web requests
- **Sites:** download.geonames.org, geonames.org
- **Settings:** `geo`
- **Functions (17):** `geo_path`, `geo_db`, `geo_countries`, `geo_names`, `geo_index`, `geo_rows`, `geo_story_names`, `geo_apply`, `geo_check`, `geo_start`, `geo_state`, `geo_lines`, `cities_build`, `word_list`, `geo_not_build`, `ev_derive_preview`, `ev_derive_build`

## flight restrictions and airspace status (FAA)

`piquet/signals.py`, lines 2012–2297. As S2 Underground's TFR-TAK does, from the FAA's public sites and nothing else: every Temporary Flight Restriction (tfr.faa.gov: the list, then each one's detail file with its areas' outlines as the FAA computes them, their altitudes as published and the times, which are UTC), and national airspace status: each airport's ground stop, ground delay program, closure and delays (nasstatus.faa.gov) and the Command Center's national advisories (fly.faa.gov: a nationwide ground stop or ATC zero is only there). Read every TFR_EVERY seconds; a list that comes back empty or halved while many are held is not believed until the next read; a TFR missing from one read is kept, marked possibly cancelled, and dropped at the next. The NOTAM's text is the authority; the map is a depiction.

- **Sends:** web requests
- **Sites:** fly.faa.gov, nasstatus.faa.gov, tfr.faa.gov
- **Settings:** `tfr`
- **Functions (10):** `tfr_cat`, `tfr_deg`, `tfr_read`, `tfr_ts`, `tfr_cycle`, `nas_airport`, `nas_national`, `nas_now`, `tfr_view`, `tfr_layer`

## what changed in 24h

`piquet/signals.py`, lines 2298–2759. Each theater's last 24 hours against its usual day: the mean and spread of the SIG_DAYS calendar days before today, as many of them as Piquet holds. A day's counts are kept in signal_days, so the usual day outlives each source's own keep (FIRMS 7 days, trackers 4). Unusual: well above the usual day; Quieter: well below a busy one; First: something where there had been none. Fewer than SIG_MIN_DAYS days held: no flag yet. A command adds up its theaters, each event once; a country takes the theaters it is in.

- **Settings:** `adv`, `air_state`, `firms`, `ioda`, `pla`, `unsc`, `war_tracks`
- **Functions (17):** `sig_db`, `sig_day`, `sig_runs`, `sig_held`, `sig_points`, `sig_series`, `sig_judge`, `sig_view`, `sig_record`, `sig_for`, `_sig_try`, `sig_record_soon`, `sig_all`, `sig_brief`, `sig_words`, `sig_text`, `sig_line`

## satellites (CelesTrak)

`piquet/signals.py`, lines 2760–2909. CelesTrak's public orbital elements (GP data, two-line element sets) for its military group and its navigation group (GPS, GLONASS, Galileo, BeiDou and the regional systems), with each object's catalogue record for its owner, launch and orbit: about 20 KB a read, read once a day while the Satellites layer is on (it is off until turned on, after its data estimate). Positions are worked out on the device from these elements (satellite.js, SGP4), so the layer moves live without any further download. Only objects with public elements are listed: the most secret ones have none.

- **Sends:** web requests
- **Sites:** celestrak.org
- **Settings:** `sat_data`, `sat_state`, `sats`
- **Functions (11):** `sat_on`, `sat_kb`, `sat_month_mb`, `sat_tle`, `sat_aff`, `sat_orbit`, `sat_rows`, `sat_cycle`, `sat_set`, `sat_status`, `sat_view`

## search advisor: proposals from what went wrong

`piquet/advisor.py`, lines 20–153. The week's refusals, bot checks, dropped connections and slower answers, per host and per search service, made into proposals with their evidence, what they would cost in news and what they would save. Low-risk ones apply themselves and wait for the owner's review; the rest wait for the owner's choice.

- **Functions (2):** `adv_value_label`, `adv_scan`

## search advisor: decisions, holds and vetoes

`piquet/advisor.py`, lines 154–289. The owner's choices (approve, not now, never, keep, veto) and what they put in place: holds on hosts, Bing's fan and gap, the hours kept clear of heavy pulls. A veto takes out whatever the decision did. Only the host and Owners decide.

- **Settings:** `adv_at`, `adv_decisions`, `adv_open`
- **Functions (8):** `adv_decisions`, `adv_suppressed`, `adv_apply`, `adv_undo`, `adv_clean`, `advisor_cycle`, `adv_view`, `adv_decide`

## Turnover Brief: its own copy of what came in

`piquet/turnover.py`, lines 21–136. Captured every TB_EVERY seconds, whether or not any screen is asleep, so an absence of a month still reads in full. Items are kept TB_KEEP_DAYS; a device's cleared marks can be taken back for TB_UNDO_DAYS.

- **Settings:** `tb_cap`
- **Functions (4):** `tb_db`, `tb_put`, `tb_event`, `tb_capture`

## Turnover Brief: a device's view, marks and decisions

`piquet/turnover.py`, lines 137–347. A device's Turnover Brief covers from when it went away (kept in tb_since until it is done) to now. The view groups nothing itself: the page lays items out by day, week or month from the span. Marks are per device.

- **Settings:** `tb_since`
- **Functions (10):** `tb_since`, `tb_open`, `tb_allowed`, `tb_view`, `tb_network`, `tb_code_say`, `tb_answers`, `tb_mark`, `tb_left`, `tb_done`

## Stack Watch: the stack

`piquet/stack.py`, lines 33–375.

- **Sites:** forum.opnsense.org, forum.proxmox.com
- **Settings:** `stack_cfg`, `stack_eol_products`, `stack_hosts`
- **Functions (21):** `sw_cfg`, `sw_cfg_save`, `as_int_`, `sw_db`, `sw_hosts`, `sw_host_save`, `sw_host_delete`, `sw_host_token`, `sw_host_by_token`, `sw_items`, `sw_item`, `_item_put`, `norm_ver`, `cpe_split`, `sw_item_clean`, `sw_item_save`, `sw_item_retire`, `sw_item_restore`, `catalog_find`, `sw_catalog_search`, `eol_versions`

## imports: SBOMs, compose files, package lists, lockfiles

`piquet/stack.py`, lines 376–785.

- **Settings:** `stack_self`
- **Functions (16):** `distro_eco`, `purl_parse`, `_part`, `parse_cyclonedx`, `parse_spdx`, `parse_compose`, `image_item`, `parse_pkglist`, `parse_lockfile`, `sw_import_read`, `sw_import_save`, `sw_script`, `os_release`, `sw_inventory_apply`, `sw_checkin`, `sw_self_inventory`

## version comparison

`piquet/stack.py`, lines 786–859.

- **Functions (5):** `_dpkg_ord`, `_dpkg_part`, `dpkg_cmp`, `gen_cmp`, `vcmp`

## matching

`piquet/stack.py`, lines 860–1015.

- **Functions (7):** `eco_ok`, `osv_affects`, `nvd_affects`, `cve_of`, `cvss3_score`, `osv_slim`, `nvd_slim`

## sources

`piquet/stack.py`, lines 1016–1396.

- **Sends:** web requests
- **Sites:** api.osv.dev, endoflife.date, epss.empiricalsecurity.com, osv-vulnerabilities.storage.googleapis.com, services.nvd.nist.gov
- **Settings:** `stack_eol`, `stack_eol_products`, `stack_feeds`, `stack_sync`
- **Functions (20):** `sw_sync`, `sw_sync_set`, `eco_top`, `sw_ecosystems`, `eco_bulk`, `json_get`, `json_post`, `vidx_put`, `osv_keys`, `osv_skip`, `osv_bulk_pull`, `osv_online`, `nvd_pull`, `nvd_one`, `epss_pull`, `epss_of`, `eol_products`, `eol_product`, `eol_release`, `feed_pull`

## findings

`piquet/stack.py`, lines 1397–1858.

- **Sends:** pushes to phones (ntfy)
- **Sites:** endoflife.date, nvd.nist.gov
- **Settings:** `stack_digest`, `stack_feeds`
- **Functions (16):** `level_for`, `fid`, `sw_findings`, `_f_put`, `hist`, `kev_index`, `_toks`, `kev_names`, `sw_match`, `sw_seen`, `sw_check`, `sw_close`, `sw_reopen`, `sw_news`, `sw_push`, `sw_host_name`

## the cycle

`piquet/stack.py`, lines 1859–1938.

- **Functions (3):** `sw_active`, `sw_every`, `stack_cycle`

## views

`piquet/stack.py`, lines 1939–2090.

- **Settings:** `stack_self`
- **Functions (9):** `sw_counts`, `sw_status`, `sw_groups`, `sw_view`, `sw_group`, `sw_item_view`, `sw_widget`, `sw_display`, `sw_estimate`

## the page's requests

`piquet/stack.py`, lines 2091–2143.

- **Functions (2):** `sw_api_get`, `sw_api_post`

## updates

`piquet/system.py`, lines 33–449. The daily check for a new version, signed updates and the Update button. Only the Update button installs.

- **Sends:** pushes to phones (ntfy)
- **Settings:** `auto_update`, `update_available`, `update_check`, `update_checked`, `update_source`, `update_timer_applied`, `verify_updates`
- **Functions (23):** `update_check_on`, `auto_update_on`, `apply_update_timer`, `apply_journal_cap`, `apply_update_script`, `trusted_signers`, `note_update_check`, `update_source`, `update_ref`, `_masked_remote`, `update_ahead`, `update_source_view`, `update_source_set`, `update_target`, `update_diverged`, `update_available`, `check_for_update`, `daily_update`, `update_check_due`, `verify_update`, `update_view`, `self_update`, `_self_update`

## activity log: the Log page's summary

`piquet/system.py`, lines 450–520. Built from the activity log in piquet/core.py: what the Log page opens with.

- **Settings:** `brief_delivery`, `fail:`, `ok:`, `sent:`
- **Functions (1):** `log_summary`

## network log: the Network page

`piquet/system.py`, lines 521–538. Built from the network log in piquet/core.py: the Network page's rows and totals.

- **Functions (1):** `net_view`

## running as a service, on each system

`piquet/system.py`, lines 539–1808. python3 intel.py install-service: a systemd user unit on Linux, a launch agent on a Mac, a task at sign-in on Windows. None needs administrator rights. uninstall-service takes it away again.

- **Sends:** Chrome page loads
- **Sites:** apple.com, schemas.microsoft.com
- **Settings:** `browser_log`, `cip_layers`, `delay_seconds`, `event_fetch_max`, `gdelt`, `health`, `host`, `per_site_parallel`, `port`, `promote_per_cycle`, `social`, `social_state`, `task:gdelt`, `usage_days`, `usage_kinds`, `usage_runs`
- **Functions (35):** `service_paths`, `service_python`, `service_unit`, `service_plist`, `service_task_xml`, `_svc_run`, `service_keep_prev`, `service_reload_steps`, `service_put_back`, `service_register`, `service_start_steps`, `service_start_text`, `service_start`, `install_service`, `service_handover_log`, `service_state`, `service_handover`, `service_remove`, `uninstall_service`, `service_label`, `service_installed`, `service_logging`, `tool_install`, `setup_install`, `boot_seconds`, `rate_view`, `bw_view`, `article_rates`, `usage_model`, `side_model`, `usage_estimate`, `runs_month`, `data_ask`, `kinds_days`, `usage_pace`

## system: restart, stop, clean sweep

`piquet/system.py`, lines 1809–2171.

- **Settings:** `delay_seconds`, `desktop_launchers`, `fail:`, `max_kbps`, `ok:`, `per_site_parallel`, `requests_per_second`, `task:`, `timeout`, `welcome_done`, `workers`
- **Functions (17):** `_flush_and_exit`, `system_kill`, `desktop_launchers`, `system_restart`, `restart_self`, `code_loads`, `system_stop`, `setup_hold`, `setup_start`, `system_resume`, `clean_sweep`, `dash_view`, `system_info`, `activity_now`, `activity_next`, `activity_query`, `activity_body`

## code map

`piquet/system.py`, lines 2172–2236. What each part of the program does, read from its files so it never goes stale: each section under a "# ====" header in intel.py or piquet/ with its file and the lines it spans, the comment that opens it, its functions, the sites it reaches, the settings it reads and what it sends. `python3 intel.py codemap` writes it to docs/CODEMAP.md; the app shows it live.

- **Sends:** email, posts to linked accounts
- **Functions (3):** `code_map`, `code_map_file`, `code_map_md`

## test runs

`piquet/system.py`, lines 2237–2249. A test from the Log page: the reader picks the button to try (every button in the program, read from its pages' code and grouped by page), starts, presses it, and ends with how it went. Everything that happened in between is kept with the test: what the reader pressed and saw (each button, each toast, each request the page made and its answer, each page error, sent from the page), and Piquet's own log, console lines and network requests of the window. Kept TEST_KEEP tests, apart from the log's 14 days. The log notes each test with a link to its results. Test mode (the Tests page) is a test of everything: on until the reader turns it off, every click and every request kept, with the Piquet functions each request ran.


## request timings

`piquet/system.py`, lines 2250–2612. How long each page request takes on this Piquet, kept so the slow ones can be found and sped up (Log page, Slowest requests). One row a path (with a map's src, since each map is built on its own): how many, the average, the slowest with its query, the last, and how many took a second or more. Saved every few minutes so a restart keeps them; Clear starts again.

- **Settings:** `req_times_since`, `req_timings`, `tests`
- **Functions (22):** `req_key`, `_req_saved_rows`, `req_note`, `req_times`, `req_times_clear`, `test_label`, `test_buttons`, `test_functions`, `test_db`, `tests_all`, `test_current`, `test_on`, `_test_where`, `test_trace_begin`, `test_trace_end`, `_test_srv_flush`, `test_start`, `test_client`, `test_end`, `test_mark`, `test_get`, `test_delete`

## program checks

`piquet/system.py`, lines 2613–2780. Piquet's own checks (tests/), run from the Tests page: in a process of their own at low priority, each from a temporary copy of the program, so they never touch this copy's data and send nothing to the network. Each check's result is written as it finishes, so the page shows how far it has got. The last CHECKS_KEEP runs are kept.

- **Settings:** `checks`
- **Functions (9):** `_checks_index`, `_checks_read`, `_checks_count`, `checks_state`, `checks_start`, `checks_stop`, `_checks_wait`, `checks_get`, `checks_delete`

## hand-kept files

`piquet/system.py`, lines 2781–2865. The files copied by hand from published sources: what each holds, which pages read it, how often it should be looked at again, and what its last review found. The Tests page lists them, each with the newest date it was checked or copied (its own "checked" and "copied" fields) and whether a review is due. Nothing here is downloaded.

- **Functions (2):** `hand_dates`, `hand_files`

## scheduler

`piquet/scheduler.py`, lines 37–670.

- **Sends:** pushes to phones (ntfy)
- **Settings:** `announce_retry`, `announced_commit`, `delaynote:`, `migrated:analyst24`, `migrated:briefs_only`, `migrated:midday`, `migrated:sent_marks`, `missed:`, `ok:`, `ok:wire`, `paused_pulls`, `pulls_paused`, `sent:`, `social`, `task:`, `withheld:`
- **Functions (28):** `_enc_cycle`, `_prose_online`, `pulls_paused`, `paused_pulls`, `set_pulls_paused`, `set_pull_paused`, `stop_pull`, `skip_topic`, `task`, `pull_flag`, `pull_label`, `update_all`, `pull_needed_since`, `prebrief_catchup`, `announce_update`, `brief_due_kind`, `midday_once`, `analyst_once`, `request_topic_once`, `briefs_only_once`, `brief_missed`, `brief_takers`, `brief_late_why`, `brief_late_note`, `brief_withheld`, `brief_delay_check`, `brief_delay_loop`, `scheduler`

## baseline plan

`piquet/baseplan.py`, lines 38–355. One press fills every picked page's starting data: its steps, laid out in time so GDELT rests and the line is paced, the total estimated first, run in the background with Stop and Go on.

- **Settings:** `baseline:`, `baseplan`, `firms`, `geo`, `s2_strike_state`
- **Functions (10):** `bp_pull_mb`, `bp_pages`, `bp_schedule`, `bp_state`, `bp_view`, `bp_wait_job`, `bp_run_step`, `bp_sleep_until`, `bp_start`, `bp_stop`

## drawing

`piquet/graphics.py`, lines 454–807. Text is wrapped by an estimate of each face's width (no fonts are measured on the server); the estimates lean wide, so a line never runs past its box.

- **Functions (17):** `gfx_wrap`, `esc`, `tspans`, `nice_num`, `gfx_sources`, `gfx_source_runs`, `gfx_source_text`, `gfx_box_for`, `gfx_map`, `ortho`, `gfx_locator`, `gfx_scale`, `gfx_ink`, `gfx_seg_hits`, `gfx_callout_place`, `gfx_callouts`, `gfx_symbol_shape`

## the map studio's drawing on a graphic

`piquet/graphics.py`, lines 808–1371. A graphic's map can be drawn on in the map studio: Edit in map editor opens a map made for the graphic (its area), every tool of the studio works on it, and Return to infographic brings it back. The server draws that map's items here in the graphic's own style, so it prints sharp; the map stays linked, so editing again opens the same drawing.

- **Sites:** w3.org
- **Functions (11):** `gfx_mapedit`, `gfx_ring_km`, `gfx_drawing`, `gfx_mark_shape`, `gfx_marks`, `gfx_bubble`, `gfx_stats`, `gfx_legend`, `_gfx_ll`, `gfx_describe`, `gfx_svg`

## drafting from what Piquet holds

`piquet/graphics.py`, lines 1372–1458.

- **Sites:** ucdp.uu.se
- **Functions (2):** `gfx_figures`, `gfx_draft`

## drafts for an editorial's Infographic page

`piquet/graphics.py`, lines 1459–1650.

- **Functions (7):** `gfx_country_box`, `gfx_draft_for`, `gfx_draft_from`, `gfx_menu`, `enc_menu_safe`, `gfx_block`, `gfx_from_map`

## into editorials and dossiers

`piquet/graphics.py`, lines 1651–1800.

- **Sends:** pushes to phones (ntfy)
- **Functions (9):** `gfx_page_html`, `gfx_targets`, `gfx_to_pub`, `gfx_send`, `gfx_many_pdf`, `gfx_many_title`, `gfx_send_many`, `gfx_wormhole_start`, `gfx_wormhole_job`

## sources to import

`piquet/graphics.py`, lines 1801–1894.

- **Functions (5):** `_src`, `_like`, `gfx_article_search`, `gfx_url_source`, `gfx_source_find`

## the snapshot: what Piquet holds for a theater

`piquet/gfxpush.py`, lines 84–304.

- **Sites:** ucdp.uu.se
- **Settings:** `war_stats`
- **Functions (13):** `gp_price_says`, `gp_costs`, `gp_forces`, `gp_casualties`, `gp_losses`, `gp_purl`, `gp_aid`, `gp_arms_items`, `gp_party_arms`, `gp_spending`, `gp_snapshot`, `gp_keep`, `gp_kept`

## the graphics

`piquet/gfxpush.py`, lines 305–405.

- **Functions (2):** `gp_graphic`, `gp_graphics`

## the PDF

`piquet/gfxpush.py`, lines 406–506.

- **Sends:** Chrome page loads
- **Functions (7):** `gp_cover`, `html_esc`, `gp_thin_path`, `gp_thin`, `gp_pdf_html`, `gp_pick`, `gp_pdf`

## the infographics pages and the kiosk widget

`piquet/gfxpush.py`, lines 507–568. Each theater's graphics (the newest of each title, and any graphic drawn on that theater's map), for a kiosk's Infographics widget to cycle. The War Room no longer shows them or pushes them: PROSE Reports carry them.

- **Functions (2):** `gp_list`, `gp_svg`

## making and sending

`piquet/gfxpush.py`, lines 569–750.

- **Sends:** pushes to phones (ntfy)
- **Functions (8):** `gp_options`, `gp_job_view`, `gp_make`, `gp_text`, `gp_send`, `gp_new_job`, `gp_start`, `gp_send_start`

## encyclopedia: editions and their store

`piquet/encyclopedia.py`, lines 24–140.

- **Functions (7):** `enc_week`, `enc_label`, `enc_signals`, `enc_headline_url`, `enc_headline_pick`, `enc_events`, `enc_incidents`

## encyclopedia: what each page needs, all from Piquet's own data

`piquet/encyclopedia.py`, lines 141–602. Nothing here is written for a page by hand at build time: the history is history.json (kept by hand, every entry with its sources), the forces are holdings.json (copied by hand from published tables, every figure linked), the strikes are the week's incidents placed at a named place, their side and reach worked out by fixed rules below.

- **Functions (17):** `enc_history`, `country_at`, `enc_side`, `enc_km`, `enc_strikes`, `enc_mapdata`, `enc_located`, `enc_twin_split`, `enc_twin_differs`, `enc_mapdata_merge`, `enc_forces`, `enc_forces_dated`, `enc_forces_years`, `enc_pla`, `enc_js`, `enc_toll`, `enc_unsc`

## encyclopedia: the words, by fixed rules

`piquet/encyclopedia.py`, lines 603–1003. Every sentence a page carries is made here from the edition's figures: no person or model writes it at build time. A headline is the outlet's own, outlet names trimmed off its end; the main events are the most reported that report fighting or talks; the drivers axis places an event by the words it uses.

- **Settings:** `unsc`
- **Functions (26):** `enc_headline`, `enc_pictures_on`, `enc_pictures`, `enc_brief_heads`, `enc_main`, `enc_main_pick`, `enc_pull`, `the_name`, `frac_word`, `times_word`, `enc_text`, `enc_un_line`, `enc_path`, `enc_list`, `enc_page_withheld`, `enc_withhold_pages`, `enc_custom_all`, `enc_custom_save`, `enc_custom_pages`, `enc_custom_file`, `enc_custom_svg`, `enc_custom_drop`, `enc_get`, `enc_keep`, `enc_prev`, `_losses_total`

## encyclopedia: which pages an edition has

`piquet/encyclopedia.py`, lines 1004–1080.

- **Functions (2):** `_fig`, `enc_pages`

## encyclopedia: building

`piquet/encyclopedia.py`, lines 1081–1437.

- **Settings:** `enc:month`, `enc:week`
- **Functions (11):** `enc_build_one`, `enc_encounters`, `enc_weeks_of`, `enc_month_ed`, `enc_build_month`, `enc_build`, `enc_cycle`, `_enc_safe`, `_enc_hand`, `enc_view`, `enc_lead_view`

## encyclopedia pages: the drawing kit

`piquet/encpages.py`, lines 27–403.

- **Sites:** w3.org
- **Functions (25):** `ep_e`, `ep_nice`, `ep_tiv`, `ep_wrap`, `ep_note`, `ep_tx`, `ep_para`, `ep_fit`, `ep_chip`, `ep_sil`, `ep_flag`, `ep_rflag`, `ep_declutter`, `ep_map`, `ep_map_h`, `ep_map_draw`, `ep_disputed_in`, `ep_leader`, `ep_tint`, `ep_svg_open`, `ep_book_head`, `ep_book_foot`, `ep_frame_house`, `ep_frame_agency`, `ep_frame_panel`

## encyclopedia pages: one edition, read for drawing

`piquet/encpages.py`, lines 404–604.

- **Functions (6):** `_confl_raw`, `enc_quarantine`, `ep_sig_name`, `ep_lead_rows`, `ep_sources_pla`, `ep_sources_lead`

## set 1: the week in numbers

`piquet/encpages.py`, lines 605–829.

- **Functions (3):** `lay_cards`, `lay_big`, `lay_strait`

## set 2: who arms whom

`piquet/encpages.py`, lines 830–1198.

- **Functions (12):** `ep_country_point`, `ep_arms_pair`, `ep_arms_tag`, `ep_arms_items`, `ep_sources_arms`, `ep_label_box`, `ep_pin`, `ep_ctext`, `lay_arms_pins`, `ep_arms_lead`, `ep_frame_wide`, `lay_actors_bars`

## set 3: the road to war

`piquet/encpages.py`, lines 1199–1374.

- **Functions (5):** `ep_hist`, `ep_sources_hist`, `ep_open_glyph`, `ep_opening`, `lay_road_opening`

## set 4: forces compared

`piquet/encpages.py`, lines 1375–1536.

- **Functions (6):** `ep_force_rows`, `ep_sources_forces`, `ep_forces_dated`, `ep_force_pubs`, `lay_waffles`, `lay_icon_rows`

## set 5: equipment lost

`piquet/encpages.py`, lines 1537–1609.

- **Functions (3):** `ep_centred_sil`, `ep_losses`, `lay_drawn_to_size`

## set 6: the map of the week

`piquet/encpages.py`, lines 1610–1750.

- **Functions (5):** `ep_fit_box`, `ep_star`, `ep_sources_strikes`, `lay_strike_arrows`, `lay_callout_map`

## theater map pages

`piquet/encpages.py`, lines 1751–2333. The Piquet Encyclopedia's map pages. A sentence for a title, a grey date line, one map in a thin frame, boxed legends and an italic footnote saying what is drawn and up to when. ACLED's events are drawn only as dots and counts, never its words.

- **Sites:** nexus-s2underground.hub.arcgis.com
- **Functions (30):** `ep_frame_theater`, `ep_day`, `ep_span_days`, `ep_wide_box`, `ep_count_r`, `ep_grid`, `ep_count_legend`, `ep_box`, `ep_hotspots`, `ep_arrow_defs`, `ep_cats`, `ep_map_foot`, `ep_map_sources`, `ep_hit`, `ep_deg`, `ep_edge_ticks`, `ep_scale_bar`, `ep_keyline`, `ep_pin_num`, `ep_note_lines`, `ep_notes`, `ep_dot`, `ep_patch_glyph`, `ep_count_glyph`, `lay_theater_callouts`, `ep_place_label`, `ep_pie`, `lay_sites_struck`, `ep_compass`, `lay_twin_48h`

## set 8: the toll

`piquet/encpages.py`, lines 2334–2445.

- **Functions (2):** `ep_casualties`, `lay_toll`

## set 7: cost and support

`piquet/encpages.py`, lines 2446–2715.

- **Functions (11):** `ep_money`, `ep_recent`, `ep_cost_rows`, `ep_sources_cost`, `ep_money_row`, `ep_ratio`, `lay_ledger`, `lay_cost_bars`, `ec_page_on`, `lay_encounters`, `lay_encounters_by`

## encyclopedia pages: the sets, rotation, the check, the store

`piquet/encpages.py`, lines 2716–3191. Each page key (ENC_PAGES) and the layouts picked for it, in the order they take turns.

- **Sites:** sipri.org
- **Functions (27):** `ep_pic_ref`, `ep_pic_map`, `ep_pics_for`, `ep_pics_on`, `ep_event_strip`, `ep_pic_uri`, `ep_pic`, `ep_pic_lic`, `ep_pic_rows`, `ep_check_pics`, `ep_check`, `ep_order`, `ep_draw_page`, `ep_free_top`, `ep_fold_in`, `ep_cost_sparse`, `ep_spend_part`, `ep_spend_src`, `ep_toll_events`, `ep_toll_sparse`, `ep_toll_part`, `ep_draw_first`, `ep_dir`, `enc_draw`, `enc_add_mapdata`, `enc_redraw`, `enc_page_svg`

## encyclopedia pages: the PDF, sends, editorials, the kiosk

`piquet/encpages.py`, lines 3192–3279.

- **Functions (3):** `enc_drawn`, `ep_evidence`, `ep_sources_html`

## claim review

`piquet/encpages.py`, lines 3280–3804. Every figure in a source table is a claim with a stable id (its entry, page and figure). Three states are set by Piquet: no link (citation incomplete), a link not yet checked (source match pending), or a figure that changed since it was reviewed (unreviewed). The rest are set by a person on the Tests page; Verified needs the evidence link (an archived copy or the data file), a note of how the figure was matched or recomputed, and records who and when. A source cited is never a figure verified.

- **Sends:** pushes to phones (ntfy), Chrome page loads, web requests
- **Sites:** archive.org
- **Settings:** `claims`, `claims_auto`, `llm`
- **Functions (28):** `claim_id`, `claims_kept`, `claim_state`, `claims_auto`, `claims_trace_archive`, `claims_trace_estimate`, `claims_trace_run`, `claims_trace_start`, `claims_trace_status`, `claim_set`, `claims_rows`, `claim_review`, `claims_view`, `claims_flagged`, `ep_evidence_note`, `ep_ed_asof`, `enc_command_lead`, `enc_pdf_html`, `enc_pdf`, `enc_zine_back`, `enc_zine_html`, `enc_zine`, `enc_send`, `enc_send_start`, `enc_to_pub`, `enc_pub_html`, `enc_toc_rows`, `enc_kiosk`

## the Piquet Encyclopedia

`piquet/encpages.py`, lines 3805–6989. Every page this instance has drawn, from every kind of edition, read as one book in the house style: cover, title page, imprint, contents, an index of figures and maps, an editor's introduction and a trends page; Part One a chapter per region (theaters, then a data page for each of their countries, from Counts), then commands, groups, profiles, themes and events; Part Two reference (notes, abbreviations, an A-Z index). The newest edition of each entry is in the book, older ones listed under it. Nothing is downloaded: it gathers pages already drawn.

- **Sends:** pushes to phones (ntfy), Chrome page loads
- **Sites:** docs.un.org, ioda.inetintel.cc.gatech.edu, research.un.org, un.org
- **Settings:** `pulls_paused`
- **Functions (129):** `lib_toc_pages`, `lib_toc_part`, `lib_kind`, `lib_files`, `lib_entries`, `lib_aor`, `lib_trim`, `lib_cmd_chapter`, `lib_sid`, `lib_groups`, `ep_ortho`, `ep_globe_centre`, `ep_globe`, `ev_gazetteer`, `ev_annotate`, `lib_handoff_rows`, `lib_handoff_pages`, `lib_handoff_svg`, `lib_gave_rows`, `gave_total`, `lib_gave_svg`, `lib_group_half`, `lib_groups_svg`, `lib_low`, `lib_fold_cost`, `ec_page_actor`, `lib_place_encounters`, `lib_book`, `lib_prefs`, `lib_view`, `lib_weekly_view`, `lib_paper`, `lib_page_svg`, `lib_ref_text`, `lib_more`, `lib_src_name`, `lib_wrap2`, `lib_toc_rows`, `lib_words`, `lib_n` …

## custom PROSE pages: made from a map

`piquet/encpages.py`, lines 6990–7074.

- **Functions (3):** `enc_custom_where`, `enc_custom_make`, `enc_custom_list`

## rebuild and draw every edition, by hand

`piquet/encpages.py`, lines 7075–7193. Every kept weekly edition of every theater (and last week's) built again from what Piquet holds now, drawn as it is built, then every month with a kept week, then last week for every area command and watched group. Started from the Tests page or the Encyclopedia page only; an update never starts it. It reads nothing from the network.

- **Sends:** Chrome page loads
- **Functions (2):** `dp_rebuild_all`, `enc_rebuild_start`

## the pre-print check

`piquet/encpages.py`, lines 7194–7326. What a careful reader would catch in an edition before it is printed or sent, kept with the edition when it is drawn and listed on the Tests page: a group roster that does not match the groups file or counts a body that only attends; figures of different years side by side; a rise or fall against a week that was never held; sources too old to stand for now. A flag never stops a drawing: the edition is built again, or the data fixed, and checked again.

- **Functions (2):** `enc_preprint`, `enc_preprint_list`

## owners: a theater, a command (c:<id>) or a group (g:<id>)

`piquet/encscopes.py`, lines 21–88. A command's or group's editions are kept, listed, drawn, printed and sent by the same code as a theater's, under an owner id that says which: "c:indopacom", "g:nato". Built every Monday after the theaters' (whose editions the command's pages read), from what Piquet already holds: nothing is downloaded. "What the command said" dropped and "Ships at sea" folded into "Forces and ships in the area" (both were mostly blank most weeks); the command's own word stays on its dashboard.

- **Functions (7):** `sc_kind`, `sc_command`, `sc_group`, `sc_owners`, `sc_base`, `sc_part`, `sc_page`

## the ships list, kept day by day

`piquet/encscopes.py`, lines 89–127.

- **Settings:** `ships_days`
- **Functions (2):** `ships_keep`, `sc_ships_week`

## a command's edition

`piquet/encscopes.py`, lines 128–256.

- **Functions (5):** `sc_week_events`, `sc_strip`, `sc_said`, `sc_costs`, `enc_build_cmd`

## a group's edition

`piquet/encscopes.py`, lines 257–391.

- **Functions (7):** `sc_grp_rx`, `sc_country_rx`, `sc_grp_reports`, `sc_compare`, `sc_gave`, `sc_unsc_week`, `enc_build_grp`

## a command's or group's monthly edition

`piquet/encscopes.py`, lines 392–530.

- **Settings:** `dep_off`
- **Functions (8):** `sc_month_base`, `sc_figs_asof`, `sc_figs_asof_line`, `sc_un_current`, `sc_month_cmd`, `sc_month_grp`, `sc_build_months`, `sc_build_all`

## the command pages

`piquet/encscopes.py`, lines 531–1021.

- **Settings:** `dep_off`
- **Functions (16):** `sc_nice_unit`, `lay_cmd_strip`, `sc_fold_posts`, `sc_posts`, `sc_posts_sum`, `sc_posts_src`, `sc_presence`, `sc_posture_lead`, `lay_cmd_posture`, `sc_force_kind`, `sc_us_kind`, `lay_cmd_forces`, `lay_cmd_ships`, `lay_cmd_said`, `sc_said_pic`, `lay_cmd_cost`

## the group pages

`piquet/encscopes.py`, lines 1022–1310.

- **Functions (8):** `grp_roster`, `grp_day`, `lay_grp_members`, `lay_grp_numbers`, `lay_grp_compare`, `lay_grp_where`, `lay_grp_meet`, `lay_grp_gave`

## encyclopedia pages in editorials

`piquet/encscopes.py`, lines 1311–1354. An editorial's Infographic block can show one encyclopedia page: "n:<owner>|<edition>|<page>". Fixed layouts: a wrong figure is put right in the data and the page drawn again, so the block has no editor.

- **Functions (2):** `sc_page_menu`, `sc_page_block`

## owners: a trace (t:<id>) or a profile (p:<id>)

`piquet/encstory.py`, lines 32–256. Editions are "ed-<YYYYMMDD>": built by hand from the trace's or profile's tab, one a day (a second build the same day replaces the first). They join no weekly schedule, no monthly edition and no kiosk.

- **Functions (12):** `es_kind`, `es_short`, `es_label`, `es_base`, `es_part`, `es_day`, `es_after`, `es_bins`, `es_places`, `es_initials`, `es_names`, `es_snip`

## a trace's edition

`piquet/encstory.py`, lines 257–454.

- **Functions (8):** `es_trace_moments`, `es_trace_spread`, `es_trace_record`, `es_pictures_on`, `es_trace_first_pic`, `es_trace_pics`, `es_trace_shared`, `enc_build_trace`

## a profile's edition

`piquet/encstory.py`, lines 455–666.

- **Sends:** web requests
- **Sites:** commons.wikimedia.org, wikidata.org
- **Functions (6):** `es_profile_moments`, `es_quotes`, `es_portrait_lic`, `es_portrait_fetch`, `es_profile_portrait`, `enc_build_profile`

## building by hand

`piquet/encstory.py`, lines 667–716.

- **Functions (4):** `enc_build_story`, `_es_hand`, `es_drop`, `es_owners`

## the drawing helpers both share

`piquet/encstory.py`, lines 717–799.

- **Functions (3):** `es_spine`, `es_bars`, `es_hbars`

## the trace pages

`piquet/encstory.py`, lines 800–1064.

- **Functions (6):** `lay_tr_numbers`, `lay_tr_time`, `lay_tr_spread`, `lay_tr_head`, `lay_tr_named`, `lay_tr_record`

## the profile pages

`piquet/encstory.py`, lines 1065–1321.

- **Sites:** wikidata.org
- **Functions (6):** `lay_pr_glance`, `lay_pr_time`, `lay_pr_conn`, `lay_pr_news`, `lay_pr_records`, `lay_pr_words`

## states, identity, hashes and audit

`piquet/proseissue.py`, lines 19–350.

- **Settings:** `prose_editors`
- **Functions (25):** `build_dir`, `sha256_file`, `build_hashes`, `build_read`, `_status_write`, `_last_line`, `audit`, `audit_read`, `audit_verify`, `build_manifest`, `build_move`, `editor_name_clean`, `editors`, `editor_name_key`, `editor_set`, `editor_identity`, `_need`, `release_check`, `release_state`, `build_verify`, `builds_list`, `build_online`, `build_current`, `issue_view`, `piqb_view`

## findings review and dispositions

`piquet/proseissue.py`, lines 351–736.

- **Functions (20):** `_json`, `finding_fp`, `finding_fps`, `finding_trend`, `finding_group`, `is_blocker`, `_norm`, `finding_element`, `dispositions`, `_rows`, `issue_findings`, `finding_by_source`, `finding_cap`, `finding_why`, `finding_sections`, `issue_dispose`, `issue_dispose_many`, `build_pages`, `build_page_svg`, `build_file`

## the issue editor: patches on the page drawings

`piquet/proseissue.py`, lines 737–1182. Each element's editable properties by tag. Nothing outside these is ever written: no href, style, script or event.

- **Functions (28):** `_tag_at`, `_attr_get`, `_attr_set`, `_text_span`, `element_props`, `edit_check`, `element_apply`, `element_claims`, `_claim_meta`, `_edits_path`, `edits_read`, `_edits_write`, `edits_active`, `pages_edited`, `_forges_mark`, `_num_attr`, `_map_sync`, `comp_with_overrides`, `draft_page_svg`, `_editable`, `issue_edit`, `_back_if_clean`, `issue_undo`, `issue_revert`, `_sess_path`, `_sess_pending`, `issue_session`, `issue_editor_view`

## the reassessment loop

`piquet/proseissue.py`, lines 1183–1400.

- **Sends:** Chrome page loads, web requests
- **Functions (8):** `issue_verifications`, `issue_reassess_run`, `issue_reassess_start`, `issue_rescore_run`, `issue_online_run`, `issue_unread_urls`, `issue_online_start`, `issue_piqb_start`

## the signed candidate and the release

`piquet/proseissue.py`, lines 1401–1589.

- **Sends:** Chrome page loads
- **Functions (8):** `sign_lines`, `issue_candidate_run`, `issue_candidate_start`, `issue_signoff`, `issue_revoke`, `signed_for`, `draft_record`, `send_record`

## access key and sign-ins

`piquet/access.py`, lines 35–244.

- **Settings:** `access_hash`, `access_key`, `access_off`, `host`, `signins`
- **Functions (18):** `local_cfg_set`, `key_hash`, `key_default`, `key_stored`, `key_is_set`, `key_ok`, `key_set`, `_tok`, `signins_load`, `_signins_save`, `signin_new`, `signin_device`, `signins_end`, `signin_out`, `signin_wait`, `signin_try`, `wait_txt`, `access_view`

## device access: what each signed-in device may do

`piquet/access.py`, lines 245–720.

- **Settings:** `access_default`, `access_profiles`, `access_ready`, `guest_access`, `tour_ready`
- **Functions (26):** `access_upgrade`, `custom_profiles`, `access_profiles`, `profile_of`, `default_profile`, `device_access`, `lock_page`, `view_pages`, `device_lock`, `device_toured`, `device_new_profile`, `guest_cfg`, `guest_save`, `guest_apply`, `guest_apply_now`, `profile_delta`, `delta_gate`, `device_set_profile`, `_profile_clean`, `profile_save`, `profile_delete`, `default_set`, `devices_access_view`, `route_need`, `access_allows`, `dossier_redact`

## widget views

`piquet/access.py`, lines 721–802. A widget view is a page the host lays out on Devices: a grid twelve columns wide of widgets, each its own size, each reading what Piquet holds and kept current: a clock, a theater's Last 24h, the War Room's Unusual list, a map, the newest Flash and Immediate events, Taiwan's PLA counts, military aircraft, internet outages, travel advisories, key actors, a note. A device can be locked to a view (Devices), as to a page, and then may read only what its widgets need. Presets are views to start from.

- **Settings:** `views`
- **Functions (6):** `views_all`, `view_clean_widget`, `view_save`, `view_delete`, `view_get`, `views_view`

## kiosk links

`piquet/access.py`, lines 803–882. A kiosk link opens one page or widget view on a screen that cannot type the key: a wall tablet, a browser left on, a Home Assistant Webpage card. Each is its own device, locked to what it shows, with its own token in the link; the page keeps the token and sends it with each request (an embedded page gets no cookies from another site), so it works inside Home Assistant's frame too. Revoke on Devices ends the link at once. Options: a slow pixel shift for screens left on, a theme, and whether it may be shown inside another site's page.

- **Settings:** `kiosks`
- **Functions (6):** `kiosks_all`, `kiosk_url`, `kiosk_save`, `kiosk_revoke`, `kiosk_of`, `kiosk_for_device`

## screen sizes

`piquet/access.py`, lines 883–937. Each device's screen, the size the Display lays its slides out to (then scaled to fit the real screen): a typical size for its kind, which the host can widen, narrow, heighten or shorten on Devices, Screens. A bigger size makes the type smaller on that screen, a smaller one bigger.

- **Functions (4):** `screen_of`, `screens_view`, `screen_save`, `kiosks_view`

## the welcome page and access requests

`piquet/access.py`, lines 938–1051. What a device that is not signed in sees: the host's own title and message over the key field, and, when the host allows it, Request access: a name, a message and a profile from those the host offers. The host decides on the Devices page (approve with a profile, deny, or deny and block); an approved device signs itself in on its next look.

- **Settings:** `access_requests`, `welcome_page`
- **Functions (8):** `welcome_cfg`, `welcome_save`, `welcome_offer`, `requests_all`, `request_new`, `request_status`, `request_decide`, `requests_view`

## connections: who is on, from what, and kick

`piquet/access.py`, lines 1052–1381.

- **Settings:** `device_bans`, `devices`
- **Functions (23):** `ua_info`, `mac_of`, `devices`, `device_save`, `device_blocked`, `bans_all`, `device_banned`, `_rdns`, `conn_seen`, `conn_bye`, `conn_end`, `conn_sweep`, `device_label`, `live_count`, `presence_view`, `kick`, `unblock`, `device_kiosk_check`, `device_remove`, `device_ban`, `device_unban`, `device_name`, `connections_view`

## what each device did

`piquet/access.py`, lines 1382–1597.

- **Settings:** `agent_proposals`, `agents`, `agents_stopped`
- **Functions (19):** `redact`, `action_words`, `_events`, `conn_page`, `conn_buttons`, `conn_action`, `conn_events`, `agents_all`, `_agents_save`, `agent_save`, `agent_public`, `agent_revoke`, `agents_stop`, `agent_reach_of`, `agent_device`, `agent_route_ok`, `agents_view`, `agent_propose`, `agent_proposal_set`

## display programs

`piquet/displays.py`, lines 19–264.

- **Settings:** `display_programs`, `display_seen`
- **Functions (14):** `disp_all`, `disp_program`, `disp_version`, `_num`, `disp_item_clean`, `disp_save`, `disp_send`, `disp_seen`, `disp_ids`, `displays_view`, `disp_pages`, `disp_item_find`, `disp_item_content`, `disp_item_img`

## the installer's choices

`piquet/desktop.py`, lines 344–528. tools/installer.py (the double-click installer) asks for shortcuts, startup, what closing the window does and what Piquet is for, then hands them here: `intel.py install-choices` with JSON on stdin. Run again it changes them, so a shortcut unticked is taken away. `intel.py install-choices --show` prints what is set now, for the installer's ticks.

- **Sites:** apple.com
- **Settings:** `install_use`
- **Functions (9):** `_desktop_dir`, `shortcut_paths`, `_linux_entry`, `_mac_bundle`, `_win_link`, `shortcut_set`, `install_state`, `install_clean`, `install_apply`

## server

`piquet/server.py`, lines 61–4007.

- **Sends:** pushes to phones (ntfy), email, Chrome page loads, web requests
- **Settings:** `adv`, `allowed_hosts`, `handoff_wh`, `host`, `install_use`, `learn_seen`, `llm`, `my_sources`, `notes_seen`, `notify_log`, `pages`, `port`, `radio_found`, `show_eps`, `social`, `social_posts`, `social_state`, `task:`, `themes_saved`, `topic_runs`, `topics`, `ucdp`, `verify_updates`, `welcome_done`
- **Functions (12):** `picture_query`, `war_view`, `theater_events`, `ucdp_view`, `signin_page`, `push_now`, `_ops`, `timezone_view`, `serve`, `server_prep`, `main`, `run_all`

## the Events chapter: the tally, Russia and NATO

`piquet/ecpages.py`, lines 773–1099.

- **Functions (7):** `ec_owner_name`, `ec_pref`, `ec_act_pref`, `lay_ec_tally`, `lay_ec_cards`, `lay_ec_nato`, `lay_ec_allies`

