import json

from werkzeug.datastructures import FileStorage

from odoo.http import request, route

from odoo.addons.web.controllers.action import Action
from odoo.addons.web.controllers.pivot import TableExporter
from odoo.addons.web.controllers.report import ReportController


class SolesReportController(ReportController):

    @route()
    def report_routes(self, reportname, docids=None, converter=None, **data):
        Screen = request.env["soles.access.screen"]
        if Screen._profile() is not None:
            report = request.env["ir.actions.report"].sudo()._get_report(reportname)
            allow = Screen._profile()["screens"].get(report.model, {}).get("allow", ())
            if ("report", False, str(report.id)) not in allow:
                Screen._require("print", report.model)
            Screen._check_action(report)
        return super().report_routes(reportname, docids=docids, converter=converter, **data)


class SolesAction(Action):

    @route()
    def load(self, action_id, context=None):
        action = super().load(action_id, context=context)
        if action and action.get("id") and action.get("type") == "ir.actions.act_window":
            request.env["soles.access.screen"]._check_action(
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
        request.env["soles.access.screen"]._require("export", model)
        return super().export_xlsx(data, **kw)
