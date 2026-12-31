import json

from werkzeug.datastructures import FileStorage

from odoo.http import request, route

from odoo.addons.web.controllers.action import Action
from odoo.addons.web.controllers.pivot import TableExporter
from odoo.addons.web.controllers.report import ReportController


class SolesReportController(ReportController):

    @route()
    def report_routes(self, reportname, docids=None, converter=None, **data):
        Profile = request.env["soles.access.profile"]
        if Profile._get() is not None:
            report = request.env["ir.actions.report"].sudo()._get_report(reportname)
            if not Profile._allows(report.model, ("report", False, str(report.id))):
                Profile._require("print", report.model)
            Profile._check_action(report)
        return super().report_routes(reportname, docids=docids, converter=converter, **data)


class SolesAction(Action):

    @route()
    def load(self, action_id, context=None):
        action = super().load(action_id, context=context)
        if action and action.get("id") and action.get("type") == "ir.actions.act_window":
            request.env["soles.access.profile"]._check_action(
                request.env[action["type"]].sudo().browse(action["id"]))
        return action


class SolesPivotExporter(TableExporter):

    @route()
    def export_xlsx(self, data, **kw):
        if isinstance(data, FileStorage):
            content = data.read()
            data.seek(0)
        else:
            content = data
        model = (json.loads(content) or {}).get("model")
        request.env["soles.access.profile"]._require("export", model)
        return super().export_xlsx(data, **kw)
