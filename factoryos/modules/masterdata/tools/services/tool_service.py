from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from factoryos.extensions import db
from factoryos.modules.masterdata.tools.models import Tool, ToolSparePart
from factoryos.modules.tool_errors.models import ToolError

from factoryos.modules.masterdata.tools.services.tool_storage_service import (
    create_tool_folders,
    save_tool_images,
    save_tool_documents,
    validate_tool_documents,
    delete_tool_images_by_ids,
    delete_tool_folder,
    rename_tool_folder
)

from factoryos.core.services.change_log_service import (
    log_change,
    build_changes
)


# =====================================================
# CREATE
# =====================================================

def create_tool(
        data,
        image_files,
        document_files=None,
        document_category="documents"
    ):

    validate_tool_documents(
        document_files,
        document_category
    )

    tool = Tool(
        # 🔹 Identifikation
        tool_no=data.get("tool_no"),
        external_tool_no=data.get("external_tool_no"),
        name=data.get("name"),
        description=data.get("description"),

        # 🔹 Hersteller / Historie
        built_by=data.get("built_by"),
        build_year=data.get("build_year") or None,
        shot_counter=data.get("shot_counter") or None,

        # 🔹 Organisation
        location=data.get("location"),
        tool_status=data.get("tool_status"),

        # 🔹 Technische Daten
        cavities=data.get("cavities") or None,
        core_pulls=data.get("core_pulls") or None,
        hotrunner_zones=data.get("hotrunner_zones") or None,

        # 🔹 Maße
        tool_weight_kg=data.get("tool_weight_kg") or None,
        tool_length_mm=data.get("tool_length_mm") or None,
        tool_width_mm=data.get("tool_width_mm") or None,
        tool_height_mm=data.get("tool_height_mm") or None,

        # 🔹 Ausstattung
        centering_nozzle_side=data.get("centering_nozzle_side"),
        centering_ejector_side=data.get("centering_ejector_side"),
        ejector_connection=data.get("ejector_connection"),
        demolding_type=data.get("demolding_type"),
        automation_type=data.get("automation_type"),

        has_conversion_kit=True if data.get("has_conversion_kit") else False,
    )

    db.session.add(tool)
    db.session.flush()

    create_tool_folders(tool.tool_no)
    saved_images=save_tool_images(tool, image_files)
    saved_documents=save_tool_documents(
        tool,
        document_files,
        category=document_category
    )


    # ==========================================
    # CHANGELOG
    # ==========================================
    log_change(
        entity_type="tool",
        entity_id=tool.id,
        entity_name=tool.tool_no,
        action="create",
        changes={
            "images_added":len(saved_images),"documents":len(saved_documents),
            "tool_no": {
                "old": None,
                "new": tool.tool_no
            }
        },
        category="masterdata"
    )

    db.session.commit()
    return tool


# =====================================================
# UPDATE
# =====================================================

def _guard_tool_history(tool):
    from factoryos.modules.production.models import MachineToolState,SetupOperation
    from factoryos.modules.production.services.machine_control_service import acquire_control_lock
    inspector=inspect(db.engine)
    if not inspector.has_table('machine_tool_states') or not inspector.has_table('setup_operations'):return
    acquire_control_lock()
    if MachineToolState.query.filter_by(tool_no=tool.tool_no).first() or SetupOperation.query.filter_by(tool_no=tool.tool_no).first():
        raise ValueError('Werkzeug hat einen Maschinenbestand oder eine Rüsthistorie. Werkzeugnummer unverändert lassen und Werkzeug nicht löschen; Bezeichnung/Status können weiter gepflegt werden.')


def update_tool(
        tool,
        data,
        image_files,
        delete_ids,
        document_files=None,
        document_category="documents"
    ):
    if data.get('tool_no')!=tool.tool_no:_guard_tool_history(tool)
    validate_tool_documents(
        document_files,
        document_category
    )

    new_data = {

        # 🔹 Identifikation
        "tool_no": data.get("tool_no"),
        "external_tool_no": data.get("external_tool_no"),
        "name": data.get("name"),
        "description": data.get("description"),

        # 🔹 Historie
        "built_by": data.get("built_by"),
        "build_year": data.get("build_year") or None,
        "shot_counter": data.get("shot_counter") or None,

        # 🔹 Organisation
        "location": data.get("location"),
        "tool_status": data.get("tool_status"),

        # 🔹 Technische Daten
        "cavities": data.get("cavities") or None,
        "core_pulls": data.get("core_pulls") or None,
        "hotrunner_zones": data.get("hotrunner_zones") or None,

        # 🔹 Maße
        "tool_weight_kg": data.get("tool_weight_kg") or None,
        "tool_length_mm": data.get("tool_length_mm") or None,
        "tool_width_mm": data.get("tool_width_mm") or None,
        "tool_height_mm": data.get("tool_height_mm") or None,

        # 🔹 Ausstattung
        "centering_nozzle_side": data.get("centering_nozzle_side"),
        "centering_ejector_side": data.get("centering_ejector_side"),
        "ejector_connection": data.get("ejector_connection"),
        "demolding_type": data.get("demolding_type"),
        "automation_type": data.get("automation_type"),

        "has_conversion_kit": True if data.get("has_conversion_kit") else False,
    }


    old_tool_no = tool.tool_no

    changes = build_changes(tool, new_data, new_data.keys())

    for key, value in new_data.items():
        setattr(tool, key, value)

    rename_tool_folder(old_tool_no, tool.tool_no)
    # Never accept an image id from a different (possibly locked) tool.
    owned_ids = {str(i.id) for i in tool.images}.intersection(map(str, delete_ids or []))
    deleted_image_count = len(owned_ids)
    delete_tool_images_by_ids(owned_ids)
    saved_images=save_tool_images(tool, image_files)
    saved_documents=save_tool_documents(
        tool,
        document_files,
        category=document_category
    )

    if saved_images:changes["images_added"]=len(saved_images)
    if deleted_image_count:changes["images_removed"]=deleted_image_count
    if saved_documents:changes["documents"]=len(saved_documents)
    if changes:
        log_change(
            entity_type="tool",
            entity_id=tool.id,
            entity_name=tool.tool_no,
            action="update",
            changes=changes,
            category="masterdata"
        )

    db.session.commit()
    return tool


# =====================================================
# DELETE
# =====================================================

def delete_tool(tool):
    _guard_tool_history(tool)

    if inspect(db.session.connection()).has_table(ToolSparePart.__tablename__) and (
        ToolSparePart.query.filter_by(tool_id=tool.id).first()
    ):
        raise ValueError("Für dieses Werkzeug sind Ersatzteile hinterlegt. Bitte den Werkzeugstatus ändern.")

    tool_name = tool.tool_no

    errors = ToolError.query.filter_by(tool_id=tool.id).all()

    for error in errors:
        db.session.delete(error)

    # 🔥 ChangeLog
    log_change(
        entity_type="tool",
        entity_id=tool.id,
        entity_name=tool_name,
        action="delete",
        category="masterdata"
    )

    db.session.delete(tool)
    try:
        db.session.flush()
    except IntegrityError as exc:
        if "Werkzeug hat Ersatzteile" not in str(exc.orig):
            raise
        raise ValueError("Für dieses Werkzeug sind Ersatzteile hinterlegt. Bitte den Werkzeugstatus ändern.") from exc
    delete_tool_folder(tool_name)
    db.session.commit()
