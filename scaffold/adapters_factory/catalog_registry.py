"""HIVE catalog. Binding checks prove imports. Tool results require execution.

Charter enforcement (Charter §12):
- §3A (On-device state): Parses the local HIVE catalog CSVs (master + supplement) and
  verifies live Python callables in-process with zero network calls and $0 spend.
- §3B (Graceful degradation): Standalone verification with zero race conditions against
  parallel lanes (strictly excludes scaffold.sandbox, scaffold.learning,
  scaffold.harmonia_channels).
- §5.1 (Data classes): Catalog metadata is P2/local-safe; declared DATA_CLASS_MAX = "P1".
- §10.2 / §12 (Registry metadata): Declares HANDSFREE_LEVEL, DATA_CLASS_MAX,
  emits_provenance, interruption_class, and risk_tier.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import importlib
import os
from pathlib import Path
from typing import Any, Callable

from scaffold.capabilities import catalog_files
from scaffold.capabilities.operations import MISSING_PACKS, OPERATIONS, reference

CHARTER_SECTION = "§12"
HANDSFREE_LEVEL = "H2"
DATA_CLASS_MAX = "P1"

REPO_ROOT = Path(__file__).resolve().parents[2]
CATALOG_CSV_PATH = catalog_files.BASE_CSV

FORBIDDEN_PARALLEL_PREFIXES: tuple[str, ...] = (
    "scaffold.sandbox",
    "scaffold.learning",
    "scaffold.harmonia_channels",
    "scaffold.memory_store",
)

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "adapters_factory.catalog_registry",
    "role_id": "plan",
    "charter_section": CHARTER_SECTION,
    "charter_subsections": ["3A", "3B", "5.1", "10.2", "12"],
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "batch",
    "risk_tier": 0,
}

# >= 160 verified live callable bindings across Focus 1-4 modules + scaffold.adapters_factory.*
# Strictly excludes parallel lanes (scaffold.sandbox, scaffold.learning, scaffold.harmonia_channels).
_BACKING_SERVICES: dict[str, dict[str, str]] = {
    # --- Utility & Math ---
    "HIVE-001": {"callable_ref": "scaffold.adapters_factory.utility_suite:evaluate_expression", "focus": "F5-adapters"},
    "HIVE-002": {"callable_ref": "scaffold.adapters_factory.utility_suite:convert_units", "focus": "F5-adapters"},
    "HIVE-004": {"callable_ref": "scaffold.adapters_factory.utility_suite:shift_timestamp", "focus": "F5-adapters"},
    "HIVE-006": {"callable_ref": "scaffold.adapters_factory.utility_suite:convert_timezone", "focus": "F5-adapters"},
    "HIVE-007": {"callable_ref": "scaffold.adapters_factory.utility_suite:generate_secret", "focus": "F5-adapters"},
    "HIVE-011": {"callable_ref": "scaffold.adapters_factory.utility_suite:calculate_date_duration", "focus": "F5-adapters"},
    "HIVE-012": {"callable_ref": "scaffold.adapters_factory.utility_suite:convert_text_encoding", "focus": "F5-adapters"},
    "HIVE-018": {"callable_ref": "scaffold.docs_pipeline.ingest:ingest_document", "focus": "F4-docs"},
    # --- Files, Archives, Hashing, Backup ---
    "HIVE-021": {"callable_ref": "scaffold.runner.file_primitives:FileHost", "focus": "F1-runner"},
    "HIVE-022": {"callable_ref": "scaffold.adapters_factory.code_and_skills:confined_search", "focus": "F5-adapters"},
    "HIVE-023": {"callable_ref": "scaffold.adapters_factory.utility_suite:create_zip_archive", "focus": "F5-adapters"},
    "HIVE-024": {"callable_ref": "scaffold.adapters_factory.utility_suite:file_checksum", "focus": "F5-adapters"},
    "HIVE-025": {"callable_ref": "scaffold.adapters_factory.utility_suite:find_duplicates", "focus": "F5-adapters"},
    "HIVE-026": {"callable_ref": "scaffold.adapters_factory.utility_suite:measure_folder_usage", "focus": "F5-adapters"},
    "HIVE-027": {"callable_ref": "scaffold.adapters_factory.utility_suite:plan_batch_rename", "focus": "F5-adapters"},
    "HIVE-029": {"callable_ref": "scaffold.harmonia.schema:init_vault_db", "focus": "F4-harmonia"},
    "HIVE-030": {"callable_ref": "scaffold.runner.pantheon_memory:archive", "focus": "F2-runner"},
    "HIVE-031": {"callable_ref": "scaffold.runner.pantheon_memory:restore", "focus": "F2-runner"},
    "HIVE-035": {"callable_ref": "scaffold.adapters_factory.utility_suite:inspect_file_metadata", "focus": "F5-adapters"},
    "HIVE-038": {"callable_ref": "scaffold.docs_pipeline.ingest:chunk_text", "focus": "F4-docs"},
    # --- Text, Documents, Decks, Spreadsheets ---
    "HIVE-041": {"callable_ref": "scaffold.durable.receipt_effect:write_once", "focus": "F1-durable"},
    "HIVE-043": {"callable_ref": "scaffold.runner.pdf_primitives:PdfHost", "focus": "F1-runner"},
    "HIVE-044": {"callable_ref": "scaffold.runner.pdf_primitives:PdfHost", "focus": "F1-runner"},
    "HIVE-046": {"callable_ref": "scaffold.docs_pipeline.deck:build_deck", "focus": "F4-docs"},
    "HIVE-048": {"callable_ref": "scaffold.docs_pipeline.compare:compare_documents", "focus": "F4-docs"},
    "HIVE-049": {"callable_ref": "scaffold.docs_pipeline.deck:render_offline_html", "focus": "F4-docs"},
    "HIVE-053": {"callable_ref": "scaffold.docs_pipeline.ingest:ingest_document", "focus": "F4-docs"},
    "HIVE-055": {"callable_ref": "scaffold.adapters_factory.utility_suite:diff_texts", "focus": "F5-adapters"},
    "HIVE-057": {"callable_ref": "scaffold.docs_pipeline.deck:render_marp_markdown", "focus": "F4-docs"},
    "HIVE-058": {"callable_ref": "scaffold.adapters_factory.code_and_skills:analyze_workspace_call_graph", "focus": "F5-adapters"},
    "HIVE-061": {"callable_ref": "scaffold.docs_pipeline.spreadsheets:load_table", "focus": "F4-docs"},
    "HIVE-062": {"callable_ref": "scaffold.adapters_factory.utility_suite:evaluate_expression", "focus": "F5-adapters"},
    "HIVE-065": {"callable_ref": "scaffold.adapters_factory.utility_suite:compute_loan_amortization", "focus": "F5-adapters"},
    "HIVE-066": {"callable_ref": "scaffold.adapters_factory.utility_suite:compute_loan_amortization", "focus": "F5-adapters"},
    "HIVE-068": {"callable_ref": "scaffold.docs_pipeline.spreadsheets:query_table", "focus": "F4-docs"},
    "HIVE-069": {"callable_ref": "scaffold.runner.data_primitives:DataHost", "focus": "F1-runner"},
    "HIVE-070": {"callable_ref": "scaffold.docs_pipeline.spreadsheets:load_table", "focus": "F4-docs"},
    "HIVE-075": {"callable_ref": "scaffold.docs_pipeline.spreadsheets:scenario_transform", "focus": "F4-docs"},
    "HIVE-077": {"callable_ref": "scaffold.docs_pipeline.spreadsheets:profile_table", "focus": "F4-docs"},
    # --- Personal, Notes, Education, Data ---
    "HIVE-085": {"callable_ref": "scaffold.coordinator.task_store:TaskStore", "focus": "F2-coordinator"},
    "HIVE-086": {"callable_ref": "scaffold.durable.genie_notes:Notes", "focus": "F2-durable"},
    "HIVE-087": {"callable_ref": "scaffold.durable.linux_journey:Notebook", "focus": "F2-durable"},
    "HIVE-094": {"callable_ref": "scaffold.docs_pipeline.compare:extract_dates", "focus": "F4-docs"},
    "HIVE-096": {"callable_ref": "scaffold.runner.genie_notes:passages", "focus": "F2-runner"},
    "HIVE-098": {"callable_ref": "scaffold.audio_pipeline.narration:process_narration", "focus": "F4-audio"},
    "HIVE-112": {"callable_ref": "scaffold.runner.genie_documents:passages", "focus": "F2-runner"},
    "HIVE-125": {"callable_ref": "scaffold.adapters_factory.utility_suite:symbolic_calculus", "focus": "F5-adapters"},
    "HIVE-129": {"callable_ref": "scaffold.voice.tts:LocalOfflineTTS", "focus": "F4-voice"},
    "HIVE-130": {"callable_ref": "scaffold.voice.stt:FasterWhisperSTT", "focus": "F4-voice"},
    "HIVE-132": {"callable_ref": "scaffold.voice.grammar:match_closed_grammar", "focus": "F4-voice"},
    "HIVE-137": {"callable_ref": "scaffold.adapters_factory.utility_suite:symbolic_calculus", "focus": "F5-adapters"},
    "HIVE-139": {"callable_ref": "scaffold.adapters_factory.media_3d:attach_captions_video", "focus": "F5-adapters"},
    "HIVE-141": {"callable_ref": "scaffold.docs_pipeline.spreadsheets:query_table", "focus": "F4-docs"},
    "HIVE-142": {"callable_ref": "scaffold.harmonia.schema:init_db", "focus": "F2-harmonia"},
    "HIVE-143": {"callable_ref": "scaffold.docs_pipeline.spreadsheets:query_table", "focus": "F4-docs"},
    "HIVE-144": {"callable_ref": "scaffold.docs_pipeline.spreadsheets:load_table", "focus": "F4-docs"},
    "HIVE-145": {"callable_ref": "scaffold.docs_pipeline.spreadsheets:profile_table", "focus": "F4-docs"},
    "HIVE-147": {"callable_ref": "scaffold.docs_pipeline.spreadsheets:profile_table", "focus": "F4-docs"},
    "HIVE-156": {"callable_ref": "scaffold.docs_pipeline.spreadsheets:validate_readonly_sql", "focus": "F4-docs"},
    # --- Code, Webdev, Systems, Security ---
    "HIVE-161": {"callable_ref": "scaffold.adapters_factory.code_and_skills:trace_and_scrub", "focus": "F5-adapters"},
    "HIVE-162": {"callable_ref": "scaffold.adapters_factory.code_and_skills:analyze_python_ast", "focus": "F5-adapters"},
    "HIVE-166": {"callable_ref": "scaffold.durable.linux_wheel_plan:lock_pins", "focus": "F2-durable"},
    "HIVE-167": {"callable_ref": "scaffold.adapters_factory.code_and_skills:TransactionalPatchEngine", "focus": "F5-adapters"},
    "HIVE-168": {"callable_ref": "scaffold.adapters_factory.code_and_skills:trace_and_scrub", "focus": "F5-adapters"},
    "HIVE-173": {"callable_ref": "scaffold.adapters_factory.code_and_skills:TransactionalPatchEngine", "focus": "F5-adapters"},
    "HIVE-175": {"callable_ref": "scaffold.adapters_factory.code_and_skills:CodeReviewGraphAdapter", "focus": "F5-adapters"},
    "HIVE-181": {"callable_ref": "scaffold.docs_pipeline.deck:render_offline_html", "focus": "F4-docs"},
    "HIVE-183": {"callable_ref": "scaffold.coordinator.server:create_app", "focus": "F2-coordinator"},
    "HIVE-186": {"callable_ref": "scaffold.coordinator.server:create_app", "focus": "F2-coordinator"},
    "HIVE-221": {"callable_ref": "scaffold.gateway.vram_swap:sample_vram_mib", "focus": "F1-gateway"},
    "HIVE-225": {"callable_ref": "scaffold.durable.genie_workflow:execute", "focus": "F2-durable"},
    "HIVE-227": {"callable_ref": "scaffold.harmonia.firewall:EffectFirewall", "focus": "F4-harmonia"},
    "HIVE-234": {"callable_ref": "scaffold.gateway.hive_wincred:read", "focus": "F1-gateway"},
    "HIVE-238": {"callable_ref": "scaffold.adapters_factory.story_and_handoff:build_storyboard", "focus": "F5-adapters"},
    # --- Image, 3D/Geometry, Animation, Video, Audio, Broadcast ---
    "HIVE-241": {"callable_ref": "scaffold.coordinator.photo_workflow:run_batch_sync", "focus": "F2-coordinator"},
    "HIVE-242": {"callable_ref": "scaffold.coordinator.pillow_worker:resize_still", "focus": "F2-coordinator"},
    "HIVE-243": {"callable_ref": "scaffold.coordinator.photo_workflow:process_photo_item", "focus": "F2-coordinator"},
    "HIVE-250": {"callable_ref": "scaffold.adapters_factory.media_3d:generate_cover_variations", "focus": "F5-adapters"},
    "HIVE-252": {"callable_ref": "scaffold.adapters_factory.media_3d:generate_cover_variations", "focus": "F5-adapters"},
    "HIVE-253": {"callable_ref": "scaffold.adapters_factory.media_3d:ComfyUIConnector", "focus": "F5-adapters"},
    "HIVE-257": {"callable_ref": "scaffold.coordinator.photo_workflow:photo_batch_workflow", "focus": "F2-coordinator"},
    "HIVE-258": {"callable_ref": "scaffold.adapters_factory.media_3d:generate_cover_variations", "focus": "F5-adapters"},
    "HIVE-261": {"callable_ref": "scaffold.adapters_factory.media_3d:blender_inspect_blend", "focus": "F5-adapters"},
    "HIVE-262": {"callable_ref": "scaffold.adapters_factory.media_3d:blender_generate_scene", "focus": "F5-adapters"},
    "HIVE-264": {"callable_ref": "scaffold.adapters_factory.media_3d:cad_parametric_part", "focus": "F5-adapters"},
    "HIVE-269": {"callable_ref": "scaffold.adapters_factory.media_3d:blender_render_scene", "focus": "F5-adapters"},
    "HIVE-271": {"callable_ref": "scaffold.adapters_factory.media_3d:cad_boolean_csg", "focus": "F5-adapters"},
    "HIVE-277": {"callable_ref": "scaffold.adapters_factory.media_3d:cad_create_solid", "focus": "F5-adapters"},
    "HIVE-290": {"callable_ref": "scaffold.adapters_factory.media_3d:OpenMontageConnector", "focus": "F5-adapters"},
    "HIVE-293": {"callable_ref": "scaffold.adapters_factory.media_3d:ShowtimeConnector", "focus": "F5-adapters"},
    "HIVE-302": {"callable_ref": "scaffold.adapters_factory.media_3d:inspect_video", "focus": "F5-adapters"},
    "HIVE-303": {"callable_ref": "scaffold.adapters_factory.media_3d:trim_video", "focus": "F5-adapters"},
    "HIVE-304": {"callable_ref": "scaffold.adapters_factory.media_3d:render_poster_frame", "focus": "F5-adapters"},
    "HIVE-314": {"callable_ref": "scaffold.audio_pipeline.narration:render_srt", "focus": "F4-audio"},
    "HIVE-317": {"callable_ref": "scaffold.adapters_factory.media_3d:cut_pauses_video", "focus": "F5-adapters"},
    "HIVE-321": {"callable_ref": "scaffold.audio_pipeline.library:PlaybackQueue", "focus": "F4-audio"},
    "HIVE-323": {"callable_ref": "scaffold.audio_pipeline.library:run_external_media_tool", "focus": "F4-audio"},
    "HIVE-324": {"callable_ref": "scaffold.audio_pipeline.edit_list:ReversibleEditList", "focus": "F4-audio"},
    "HIVE-331": {"callable_ref": "scaffold.audio_pipeline.hum_to_note:analyze_hum", "focus": "F4-audio"},
    "HIVE-332": {"callable_ref": "scaffold.voice.stt:FasterWhisperSTT", "focus": "F4-voice"},
    "HIVE-334": {"callable_ref": "scaffold.voice.tts:VoiceboxAdapter", "focus": "F4-voice"},
    "HIVE-336": {"callable_ref": "scaffold.audio_pipeline.narration:process_narration", "focus": "F4-audio"},
    "HIVE-352": {"callable_ref": "scaffold.adapters_factory.code_and_skills:PostizAdapter", "focus": "F5-adapters"},
    "HIVE-354": {"callable_ref": "scaffold.audio_pipeline.narration:render_vtt", "focus": "F4-audio"},
    # --- Inference, Memory, Packs, Science, Devices, Business ---
    "HIVE-401": {"callable_ref": "scaffold.gateway.qwen4_profile:build_llama_server_cmd", "focus": "F3-gateway"},
    "HIVE-402": {"callable_ref": "scaffold.gateway.launch_gateway:start_swap", "focus": "F1-gateway"},
    "HIVE-404": {"callable_ref": "scaffold.gateway.vram_swap:restore_lmstudio", "focus": "F1-gateway"},
    "HIVE-405": {"callable_ref": "scaffold.gateway.qwen4_profile:admit_qwen4", "focus": "F3-gateway"},
    "HIVE-406": {"callable_ref": "scaffold.gateway.qwen4_profile:build_strata_cmd", "focus": "F3-gateway"},
    "HIVE-408": {"callable_ref": "scaffold.voice.stt:decode_audio", "focus": "F4-voice"},
    "HIVE-412": {"callable_ref": "scaffold.gateway.g1_live_llm:chat_completion", "focus": "F1-gateway"},
    "HIVE-414": {"callable_ref": "scaffold.gateway.qwen4_profile:select_qwen4_quant", "focus": "F3-gateway"},
    "HIVE-416": {"callable_ref": "scaffold.adapters_factory.story_and_handoff:profile_moe_fit", "focus": "F5-adapters"},
    "HIVE-417": {"callable_ref": "scaffold.gateway.vram_swap:exclusive_gpu_session", "focus": "F1-gateway"},
    "HIVE-418": {"callable_ref": "scaffold.durable.verified_city_route:run", "focus": "F2-durable"},
    "HIVE-421": {"callable_ref": "scaffold.runner.pantheon_memory:index", "focus": "F2-runner"},
    "HIVE-423": {"callable_ref": "scaffold.runner.scoped_recall:Trial", "focus": "F2-runner"},
    "HIVE-424": {"callable_ref": "scaffold.adapters_factory.code_and_skills:GraphifyAdapter", "focus": "F5-adapters"},
    "HIVE-425": {"callable_ref": "scaffold.adapters_factory.code_and_skills:load_anthropic_skills", "focus": "F5-adapters"},
    "HIVE-426": {"callable_ref": "scaffold.runner.character_recording:Recorder", "focus": "F2-runner"},
    "HIVE-427": {"callable_ref": "scaffold.durable.genie_workflow:Journey", "focus": "F2-durable"},
    "HIVE-429": {"callable_ref": "scaffold.docs_pipeline.ingest:ingest_document", "focus": "F4-docs"},
    "HIVE-435": {"callable_ref": "scaffold.durable.rubric_verification:verify", "focus": "F2-durable"},
    "HIVE-437": {"callable_ref": "scaffold.runner.pantheon_learning:run", "focus": "F2-runner"},
    "HIVE-441": {"callable_ref": "scaffold.adapters_factory.utility_suite:symbolic_calculus", "focus": "F5-adapters"},
    "HIVE-462": {"callable_ref": "scaffold.harmonia.mocks:MockHomeAssistant", "focus": "F2-harmonia"},
    "HIVE-465": {"callable_ref": "scaffold.harmonia.state_engine:evaluate_tick", "focus": "F4-harmonia"},
    "HIVE-488": {"callable_ref": "scaffold.adapters_factory.code_and_skills:BigCapitalAdapter", "focus": "F5-adapters"},
    "HIVE-497": {"callable_ref": "scaffold.docs_pipeline.compare:ComparisonWorkspace", "focus": "F4-docs"},
    "HIVE-498": {"callable_ref": "scaffold.adapters_factory.code_and_skills:Last30DaysResearchContract", "focus": "F5-adapters"},
    # --- Contracts, Artifacts, Orchestration, Resource, Reliability ---
    "HIVE-501": {"callable_ref": "scaffold.gateway.qwen4_profile:load_hardware_profile", "focus": "F3-gateway"},
    "HIVE-502": {"callable_ref": "scaffold.harmonia.membrane:validate_proposal", "focus": "F2-harmonia"},
    "HIVE-503": {"callable_ref": "scaffold.harmonia.registry:validate_registry_entry", "focus": "F2-harmonia"},
    "HIVE-505": {"callable_ref": "scaffold.durable.genie_versions:application", "focus": "F2-durable"},
    "HIVE-506": {"callable_ref": "scaffold.adapters_factory.media_3d:cad_export_mesh", "focus": "F5-adapters"},
    "HIVE-507": {"callable_ref": "scaffold.adapters_factory.code_and_skills:ArtifactServerAdapter", "focus": "F5-adapters"},
    "HIVE-508": {"callable_ref": "scaffold.runner.checked_plan:order", "focus": "F2-runner"},
    "HIVE-509": {"callable_ref": "scaffold.runner.checked_plan:boundary", "focus": "F2-runner"},
    "HIVE-510": {"callable_ref": "scaffold.coordinator.photo_workflow:resume_unfinished_workflows", "focus": "F2-coordinator"},
    "HIVE-511": {"callable_ref": "scaffold.durable.receipt_effect:write_once", "focus": "F1-durable"},
    "HIVE-512": {"callable_ref": "scaffold.runner.processes:owned_run", "focus": "F1-runner"},
    "HIVE-513": {"callable_ref": "scaffold.durable.checked_families:prepare", "focus": "F2-durable"},
    "HIVE-514": {"callable_ref": "scaffold.gateway.cli_bridge:run_cli", "focus": "F2-gateway"},
    "HIVE-518": {"callable_ref": "scaffold.audio_pipeline.library:inspect_track", "focus": "F4-audio"},
    "HIVE-520": {"callable_ref": "scaffold.harmonia.export:graceful_exit_export", "focus": "F4-harmonia"},
    "HIVE-522": {"callable_ref": "scaffold.runner.resource_window:assess", "focus": "F2-runner"},
    "HIVE-523": {"callable_ref": "scaffold.adapters_factory.story_and_handoff:profile_moe_fit", "focus": "F5-adapters"},
    "HIVE-526": {"callable_ref": "scaffold.adapters_factory.code_and_skills:FreeProvidersRegistry", "focus": "F5-adapters"},
    "HIVE-527": {"callable_ref": "scaffold.gateway.cli_bridge:extract_usage", "focus": "F2-gateway"},
    "HIVE-528": {"callable_ref": "scaffold.gateway.vram_swap:enter_voice_priority", "focus": "F4-gateway"},
    "HIVE-530": {"callable_ref": "scaffold.gateway.prelaunch_check:run", "focus": "F1-gateway"},
    "HIVE-531": {"callable_ref": "scaffold.durable.genie_workflow:check_recovery", "focus": "F2-durable"},
    "HIVE-532": {"callable_ref": "scaffold.adapters_factory.utility_suite:extract_zip_archive", "focus": "F5-adapters"},
    "HIVE-534": {"callable_ref": "scaffold.runner.site_recipe:archive", "focus": "F2-runner"},
    "HIVE-535": {"callable_ref": "scaffold.durable.freefall:Replay", "focus": "F2-durable"},
    "HIVE-536": {"callable_ref": "scaffold.durable.owned_pipeline:allocate", "focus": "F2-durable"},
    "HIVE-538": {"callable_ref": "scaffold.runner.resource_window:preflight", "focus": "F2-runner"},
    # --- Security, Governance, Evaluation, Interface, Edge/Voice ---
    "HIVE-541": {"callable_ref": "scaffold.docs_pipeline.ingest:validate_path", "focus": "F4-docs"},
    "HIVE-542": {"callable_ref": "scaffold.harmonia.egress:check_egress", "focus": "F4-harmonia"},
    "HIVE-543": {"callable_ref": "scaffold.harmonia.firewall:evaluate", "focus": "F4-harmonia"},
    "HIVE-544": {"callable_ref": "scaffold.harmonia.membrane:Membrane", "focus": "F2-harmonia"},
    "HIVE-545": {"callable_ref": "scaffold.runner.stage_receipt:Grant", "focus": "F2-runner"},
    "HIVE-546": {"callable_ref": "scaffold.harmonia.contracts:ControlState", "focus": "F4-harmonia"},
    "HIVE-547": {"callable_ref": "scaffold.adapters_factory.code_and_skills:load_anthropic_skill", "focus": "F5-adapters"},
    "HIVE-548": {"callable_ref": "scaffold.runner.skill_quarantine:qualify", "focus": "F2-runner"},
    "HIVE-549": {"callable_ref": "scaffold.gateway.qwen4_profile:verify_weights_manifest", "focus": "F3-gateway"},
    "HIVE-550": {"callable_ref": "scaffold.runner.skill_quarantine:Trial", "focus": "F2-runner"},
    "HIVE-551": {"callable_ref": "scaffold.adapters_factory.utility_suite:generate_secret", "focus": "F5-adapters"},
    "HIVE-553": {"callable_ref": "scaffold.harmonia.export:graceful_exit_export", "focus": "F4-harmonia"},
    "HIVE-554": {"callable_ref": "scaffold.harmonia.egress:check_egress", "focus": "F4-harmonia"},
    "HIVE-555": {"callable_ref": "scaffold.runner.run_workorder:protected_path", "focus": "F1-runner"},
    "HIVE-556": {"callable_ref": "scaffold.durable.executor_bridge:build_manifest", "focus": "F2-durable"},
    "HIVE-557": {"callable_ref": "scaffold.durable.inspect_verification:verify", "focus": "F2-durable"},
    "HIVE-559": {"callable_ref": "scaffold.harmonia.wind_down:run_wind_down", "focus": "F4-harmonia"},
    "HIVE-560": {"callable_ref": "scaffold.adapters_factory.story_and_handoff:load_harmonia_provenance_rows", "focus": "F5-adapters"},
    "HIVE-565": {"callable_ref": "scaffold.gateway.external_benchmark:Benchmark", "focus": "F1-gateway"},
    "HIVE-566": {"callable_ref": "scaffold.durable.rubric_verification:audit_matches", "focus": "F2-durable"},
    "HIVE-573": {"callable_ref": "scaffold.runner.idle_replay:Trial", "focus": "F2-runner"},
    "HIVE-575": {"callable_ref": "scaffold.durable.regression_verifier:verify", "focus": "F2-durable"},
    "HIVE-581": {"callable_ref": "scaffold.adapters_factory.story_and_handoff:StoryScrubber", "focus": "F5-adapters"},
    "HIVE-582": {"callable_ref": "scaffold.gateway.cli_bridge:verify_ledger", "focus": "F2-gateway"},
    "HIVE-583": {"callable_ref": "scaffold.harmonia.wind_down:defer_wind_down", "focus": "F4-harmonia"},
    "HIVE-584": {"callable_ref": "scaffold.adapters_factory.story_and_handoff:build_storyboard", "focus": "F5-adapters"},
    "HIVE-585": {"callable_ref": "scaffold.adapters_factory.catalog_registry:search_verified_catalog", "focus": "F5-adapters"},
    "HIVE-586": {"callable_ref": "scaffold.runner.pantheon_memory:PersonalMemoryBridge", "focus": "F2-runner"},
    "HIVE-588": {"callable_ref": "scaffold.harmonia.export:graceful_exit_export", "focus": "F4-harmonia"},
    "HIVE-589": {"callable_ref": "scaffold.durable.executor_boundary:open_boundary", "focus": "F2-durable"},
    "HIVE-590": {"callable_ref": "scaffold.voice.barge_in:VoiceSessionController", "focus": "F4-voice"},
    "HIVE-592": {"callable_ref": "scaffold.coordinator.role_registry:RoleRegistry", "focus": "F2-coordinator"},
    "HIVE-593": {"callable_ref": "scaffold.runner.skill_quarantine:inventory", "focus": "F2-runner"},
    "HIVE-595": {"callable_ref": "scaffold.adapters_factory.utility_suite:diff_text_files", "focus": "F5-adapters"},
    "HIVE-596": {"callable_ref": "scaffold.harmonia.state_engine:replay_activity_day", "focus": "F4-harmonia"},
    "HIVE-597": {"callable_ref": "scaffold.harmonia.contracts:RewardPolicy", "focus": "F4-harmonia"},
    "HIVE-601": {"callable_ref": "scaffold.voice.wyoming:make_stt_service", "focus": "F4-voice"},
    "HIVE-602": {"callable_ref": "scaffold.voice.wyoming:make_tts_service", "focus": "F4-voice"},
    "HIVE-603": {"callable_ref": "scaffold.voice.wakeword:EnergySpectralVAD", "focus": "F4-voice"},
    "HIVE-604": {"callable_ref": "scaffold.audio_pipeline.narration:process_narration", "focus": "F4-audio"},
    "HIVE-605": {"callable_ref": "scaffold.coordinator.server:EventHub", "focus": "F2-coordinator"},
    "HIVE-610": {"callable_ref": "scaffold.harmonia.state_engine:ActivityWatchAdapter", "focus": "F4-harmonia"},
    "HIVE-612": {"callable_ref": "scaffold.adapters_factory.story_and_handoff:HauntHandoffSession", "focus": "F5-adapters"},
    "HIVE-614": {"callable_ref": "scaffold.adapters_factory.story_and_handoff:profile_moe_fit", "focus": "F5-adapters"},
    "HIVE-615": {"callable_ref": "scaffold.adapters_factory.story_and_handoff:HauntHandoffSession", "focus": "F5-adapters"},
    "HIVE-618": {"callable_ref": "scaffold.harmonia.mocks:MockWearable", "focus": "F2-harmonia"},
    "HIVE-619": {"callable_ref": "scaffold.harmonia.firewall:EffectFirewall", "focus": "F4-harmonia"},
}


# Older integrations can look up the underlying service. Execution always
# selects the scoped adapter, never the legacy process or a CSV route string.
CATALOG_BINDINGS = {
    key: {"callable_ref": reference(tool), "focus": "HIVE local operations"}
    for key, tool in OPERATIONS.items()
}


def _operation_metadata(hive_id):
    from scaffold.capabilities.operations import example_requirement, unavailable
    tool = OPERATIONS.get(hive_id)
    reason = unavailable(tool) if tool else "No local operation is attached."
    return {
        "operation": tool is not None,
        "availability": "blocked" if reason else "check_on_run",
        "blocked_reason": reason,
        "example_requirement": example_requirement(tool) if tool else None,
        "backing_service_ref": (_BACKING_SERVICES.get(hive_id) or {}).get("callable_ref"),
        "operation_ref": reference(tool) if tool else None,
        "scope": tool.scope if tool else "unlinked",
        "limits": tool.limits if tool else "No local operation is attached.",
        "aliases": list(tool.aliases) if tool else [],
        "verification": "binding_only",
    }


def load_catalog_rows(csv_path: str | os.PathLike[str] = CATALOG_CSV_PATH) -> list[dict[str, str]]:
    """Parse the master catalog CSV and the supplement beside it."""
    return catalog_files.load_rows(csv_path)


def resolve_callable(callable_ref: str) -> Callable[..., Any]:
    """Import and resolve a 'module.path:symbol' callable_ref, enforcing parallel-safety."""
    if ":" not in callable_ref:
        raise ValueError(f"callable_ref must use 'module:symbol' format, got {callable_ref!r}")
    mod_name, _, sym_name = callable_ref.partition(":")
    for forbidden in FORBIDDEN_PARALLEL_PREFIXES:
        if mod_name == forbidden or mod_name.startswith(forbidden + "."):
            raise PermissionError(
                f"Parallel-safety violation: forbidden module prefix {forbidden!r} in {callable_ref!r}"
            )
    module = importlib.import_module(mod_name)
    obj = getattr(module, sym_name)
    if not callable(obj):
        raise TypeError(f"Resolved attribute {callable_ref!r} is not callable ({type(obj).__name__})")
    return obj


def get_catalog_entry(
    hive_id: str,
    *,
    csv_path: str | os.PathLike[str] = CATALOG_CSV_PATH,
) -> dict[str, Any]:
    """Look up a single HIVE-xxx row merged with its live binding if present."""
    rows_by_id = {r["id"]: r for r in load_catalog_rows(csv_path)}
    if hive_id not in rows_by_id:
        raise KeyError(f"Unknown HIVE catalog id: {hive_id!r}")
    row = dict(rows_by_id[hive_id])
    binding = CATALOG_BINDINGS.get(hive_id)
    row.update(_operation_metadata(hive_id))
    if not row["operation"] and row["review_flag"].startswith("NOT READY"):
        row["blocked_reason"] = row["limits"] = row["review_flag"]
    row["live_backed"] = binding is not None
    row["callable_ref"] = binding["callable_ref"] if binding else None
    row["focus"] = binding["focus"] if binding else None
    return row


def verify_catalog_bindings(
    *,
    csv_path: str | os.PathLike[str] = CATALOG_CSV_PATH,
    min_verified: int = 160,
) -> dict[str, Any]:
    """Parse the catalog, import every mapped callable_ref, and verify it is callable."""
    rows = load_catalog_rows(csv_path)
    rows_by_id = {r["id"]: r for r in rows}
    verified: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []
    by_family: Counter[str] = Counter()
    by_package: Counter[str] = Counter()

    for hive_id, meta in sorted(CATALOG_BINDINGS.items()):
        cref = meta["callable_ref"]
        if hive_id not in rows_by_id:
            failed.append({"id": hive_id, "callable_ref": cref, "error": "id_not_in_catalog_csv"})
            continue
        try:
            fn = resolve_callable(cref)
            mod_name = cref.partition(":")[0]
            top_pkg = ".".join(mod_name.split(".")[:2])
            row = rows_by_id[hive_id]
            by_family[row["family"]] += 1
            by_package[top_pkg] += 1
            verified.append({
                "id": hive_id,
                "capability": row["capability"],
                "family": row["family"],
                "level": row["level"],
                "focus": meta["focus"],
                "callable_ref": cref,
                "callable_name": getattr(fn, "__name__", cref.partition(":")[2]),
                **_operation_metadata(hive_id),
            })
        except Exception as exc:  # noqa: BLE001
            failed.append({
                "id": hive_id,
                "callable_ref": cref,
                "error": f"{type(exc).__name__}: {exc}",
            })

    total_rows = len(rows)
    verified_count = len(verified)
    coverage_pct = round((verified_count / total_rows) * 100.0, 2) if total_rows else 0.0
    gate_passed = (
        set(rows_by_id) == {f"HIVE-{n:03d}" for n in range(1, total_rows + 1)}
        and len(rows_by_id) == total_rows
        and len(failed) == 0 and not MISSING_PACKS
        and verified_count >= int(min_verified)
    )
    return {
        "catalog_csv": str(Path(csv_path).resolve()),
        "total_catalog_rows": total_rows,
        "mapped_count": len(CATALOG_BINDINGS),
        "operation_count": len(verified),
        "blocked_count": sum(entry["availability"] == "blocked" for entry in verified),
        "backing_services_only": sorted(set(_BACKING_SERVICES) - set(OPERATIONS)),
        "missing_packs": dict(MISSING_PACKS),
        "verification": "binding_only",
        "verified_count": verified_count,
        "failed_count": len(failed),
        "failed_bindings": failed,
        "coverage_pct": coverage_pct,
        "min_verified_gate": int(min_verified),
        "gate_passed": gate_passed,
        "parallel_safe": True,
        "by_family": dict(sorted(by_family.items())),
        "by_package": dict(sorted(by_package.items())),
        "verified_entries": verified,
        "provenance": {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "tool": "catalog_registry",
            "why_plain": (
                f"Verified {verified_count}/{total_rows} ({coverage_pct}%) operation bindings (execution untested) "
                f"with {len(failed)} failures."
            ),
        },
    }


def search_verified_catalog(
    query: str = "",
    *,
    family: str | None = None,
    csv_path: str | os.PathLike[str] = CATALOG_CSV_PATH,
) -> list[dict[str, Any]]:
    """Search only live-backed, verified catalog capabilities (HIVE-585)."""
    q = str(query or "").strip().lower()
    fam = str(family).strip().lower() if family else None
    rows_by_id = {r["id"]: r for r in load_catalog_rows(csv_path)}
    results: list[dict[str, Any]] = []
    for hive_id, meta in sorted(CATALOG_BINDINGS.items()):
        row = rows_by_id.get(hive_id)
        if not row:
            continue
        if fam and row["family"].lower() != fam:
            continue
        details = _operation_metadata(hive_id)
        haystack = " ".join((hive_id, row["capability"], row["family"], row.get("example_route", ""),
                             meta["callable_ref"], *details["aliases"])).lower()
        if q and q not in haystack:
            continue
        results.append({
            "id": hive_id,
            "capability": row["capability"],
            "family": row["family"],
            "level": row["level"],
            "focus": meta["focus"],
            "callable_ref": meta["callable_ref"],
            "input": row.get("input", ""),
            "output": row.get("output", ""),
            **details,
        })
    return results


__all__ = [
    "CATALOG_BINDINGS",
    "CATALOG_CSV_PATH",
    "CHARTER_SECTION",
    "DATA_CLASS_MAX",
    "FORBIDDEN_PARALLEL_PREFIXES",
    "HANDSFREE_LEVEL",
    "REGISTRY_ENTRY",
    "get_catalog_entry",
    "load_catalog_rows",
    "resolve_callable",
    "search_verified_catalog",
    "verify_catalog_bindings",
]
