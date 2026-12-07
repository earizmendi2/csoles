import ast

from odoo import api, fields, models, tools


class SolesApprovalTimeReport(models.Model):
    """Tiempos por solicitud de aprobación (de envío a decisión) y ciclo de la cotización."""

    _name = "soles.approval.time.report"
    _description = "Tiempos de aprobación (por solicitud)"
    _auto = False
    _order = "date_sent desc"

    request_id = fields.Many2one("soles.approval.request", "Solicitud", readonly=True)
    order_id = fields.Many2one("sale.order", "Cotización", readonly=True)
    partner_id = fields.Many2one("res.partner", "Cliente", readonly=True)
    requester_id = fields.Many2one("res.users", "Vendedor", readonly=True)
    team_id = fields.Many2one("crm.team", "Equipo de ventas", readonly=True)
    company_id = fields.Many2one("res.company", "Compañía", readonly=True)
    final_approver_id = fields.Many2one("res.users", "Decidió (último paso)", readonly=True)
    date_sent = fields.Datetime("Enviada", readonly=True)
    date_decided = fields.Datetime("Decidida", readonly=True)
    state = fields.Selection([
        ("pending", "Pendiente"), ("approved", "Aprobada"),
        ("rejected", "Rechazada"), ("cancel", "Cancelada"),
    ], string="Resultado", readonly=True)
    round_number = fields.Integer("Ronda", readonly=True, aggregator="max")
    max_excess = fields.Float("Puntos fuera de rango", readonly=True, aggregator="avg", digits=(16, 2))
    duration_hours = fields.Float("Horas (calendario)", readonly=True, aggregator="avg", digits=(16, 2))
    duration_work_hours = fields.Float("Horas laborales", readonly=True, aggregator="avg", digits=(16, 2))
    max_duration_hours = fields.Float("Máx. horas (calendario)", readonly=True, aggregator="max", digits=(16, 2))
    max_duration_work_hours = fields.Float("Máx. horas laborales", readonly=True, aggregator="max",
                                           digits=(16, 2))
    cycle_hours = fields.Float("Ciclo cotización (h calendario)", readonly=True, aggregator="avg",
                               digits=(16, 2))
    cycle_work_hours = fields.Float("Ciclo cotización (h laborales)", readonly=True, aggregator="avg",
                                    digits=(16, 2))
    reassign_count = fields.Integer("Reasignaciones", readonly=True)
    timed_out = fields.Boolean("Venció algún paso", readonly=True)
    request_count = fields.Integer("# Solicitudes", readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(f"""
            CREATE OR REPLACE VIEW {self._table} AS (
                SELECT r.id AS id, r.id AS request_id, r.order_id, r.partner_id, r.requester_id,
                       r.team_id, r.company_id,
                       (SELECT st.decided_by_id FROM soles_approval_step st
                         WHERE st.request_id = r.id AND st.decided_by_id IS NOT NULL
                         ORDER BY st.sequence DESC LIMIT 1) AS final_approver_id,
                       COALESCE(r.date_sent, r.create_date) AS date_sent, r.date_decided, r.state,
                       r.round_number, r.max_excess,
                       NULLIF(r.duration_hours, 0) AS duration_hours,
                       NULLIF(r.duration_work_hours, 0) AS duration_work_hours,
                       NULLIF(r.duration_hours, 0) AS max_duration_hours,
                       NULLIF(r.duration_work_hours, 0) AS max_duration_work_hours,
                       NULLIF(r.cycle_hours, 0) AS cycle_hours,
                       NULLIF(r.cycle_work_hours, 0) AS cycle_work_hours,
                       r.reassign_count, r.timed_out, 1 AS request_count
                  FROM soles_approval_request r
            )
        """)


class SolesApprovalStepTimeReport(models.Model):
    """Tiempos por paso / aprobador: quién tarda más en responder."""

    _name = "soles.approval.step.time.report"
    _description = "Tiempos de aprobación (por aprobador)"
    _auto = False
    _order = "date_start desc"

    step_id = fields.Many2one("soles.approval.step", "Paso (registro)", readonly=True)
    request_id = fields.Many2one("soles.approval.request", "Solicitud", readonly=True)
    order_id = fields.Many2one("sale.order", "Cotización", readonly=True)
    requester_id = fields.Many2one("res.users", "Vendedor", readonly=True)
    approver_id = fields.Many2one("res.users", "Aprobador", readonly=True)
    rule_id = fields.Many2one("soles.approval.rule", "Paso de matriz", readonly=True)
    approval_team_id = fields.Many2one("soles.approval.team", "Equipo de aprobación", readonly=True)
    step_name = fields.Char("Paso", readonly=True)
    date_start = fields.Datetime("Inicio", readonly=True)
    decided_date = fields.Datetime("Decisión", readonly=True)
    state = fields.Selection([
        ("waiting", "En espera"), ("current", "En curso"), ("approved", "Aprobado"),
        ("rejected", "Rechazado"), ("skipped", "Omitido"),
    ], string="Resultado del paso", readonly=True)
    duration_hours = fields.Float("Horas (calendario)", readonly=True, aggregator="avg", digits=(16, 2))
    duration_work_hours = fields.Float("Horas laborales", readonly=True, aggregator="avg", digits=(16, 2))
    max_duration_hours = fields.Float("Máx. horas (calendario)", readonly=True, aggregator="max", digits=(16, 2))
    max_duration_work_hours = fields.Float("Máx. horas laborales", readonly=True, aggregator="max",
                                           digits=(16, 2))
    reassign_count = fields.Integer("Reasignaciones", readonly=True)
    timed_out = fields.Boolean("Venció", readonly=True)
    step_count = fields.Integer("# Pasos", readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(f"""
            CREATE OR REPLACE VIEW {self._table} AS (
                SELECT s.id AS id, s.id AS step_id, s.request_id, r.order_id, r.requester_id,
                       COALESCE(s.decided_by_id,
                                (SELECT rel.user_id FROM soles_approval_step_user_rel rel
                                  WHERE rel.step_id = s.id ORDER BY rel.user_id LIMIT 1)) AS approver_id,
                       s.rule_id, s.approval_team_id, s.name AS step_name, s.date_start, s.decided_date,
                       s.state,
                       NULLIF(s.duration_hours, 0) AS duration_hours,
                       NULLIF(s.duration_work_hours, 0) AS duration_work_hours,
                       NULLIF(s.duration_hours, 0) AS max_duration_hours,
                       NULLIF(s.duration_work_hours, 0) AS max_duration_work_hours,
                       s.reassign_count, s.timed_out, 1 AS step_count
                  FROM soles_approval_step s
                  JOIN soles_approval_request r ON r.id = s.request_id
                 WHERE s.date_start IS NOT NULL
            )
        """)


class SolesApprovalTimeActions(models.AbstractModel):
    _name = "soles.approval.time.actions"
    _description = "Acciones de reportes de tiempos"

    @api.model
    def action_open(self, model):
        """Abre el reporte con las medidas según 'Medir tiempos en' de Ajustes."""
        working = self.env["soles.pricing.engine"]._soles_time_basis() == "working"
        avg, mx = ("duration_work_hours", "max_duration_work_hours") if working else \
            ("duration_hours", "max_duration_hours")
        measures = [avg, mx, "request_count" if model == "soles.approval.time.report" else "step_count"]
        if model == "soles.approval.time.report":
            measures.append("cycle_work_hours" if working else "cycle_hours")
            name = "Tiempos de aprobación por solicitud"
            xmlid = "soles_pricing.action_soles_approval_time_report"
        else:
            name = "Tiempos de aprobación por aprobador"
            xmlid = "soles_pricing.action_soles_approval_step_time_report"
        action = self.env["ir.actions.act_window"]._for_xml_id(xmlid)
        ctx = dict(ast.literal_eval(action.get("context") or "{}"), pivot_measures=measures,
                   graph_measure=avg)
        action.update({"name": name, "context": ctx})
        return action
