from project.api.views_ticketing_public import support_email_tracking, support_public_form
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.staticfiles.views import serve
from django.urls import path, include
from django.urls.conf import re_path

import project
from project import routing
from project.channel_chat_views import channel_send_message, channel_panel_detail, channel_panel_data, channel_chat_page
from project.views import HomeView, DashboardView, WorkspaceListView, WorkspaceCreateView, WorkspaceDetailView, \
    WorkspaceUpdateView, WorkspaceBrandingView, KeyResultDetailView, KeyResultDeleteView, KeyResultUpdateView, KeyResultCreateView, \
    KeyResultListView, ObjectiveArchiveView, ObjectiveDeleteView, ObjectiveUpdateView, ObjectiveDetailView, \
    ObjectiveCreateView, ObjectiveListView, WorkspaceSettingsDeleteView, WorkspaceSettingsUpdateView, \
    WorkspaceSettingsDetailView, WorkspaceSettingsCreateView, WorkspaceSettingsListView, APIKeyDeleteView, \
    APIKeyUpdateView, APIKeyDetailView, APIKeyCreateView, APIKeyListView, SprintRetrospectiveDeleteView, \
    SprintRetrospectiveUpdateView, SprintRetrospectiveDetailView, SprintRetrospectiveCreateView, \
    SprintRetrospectiveListView, SprintReviewDeleteView, SprintReviewUpdateView, SprintReviewDetailView, \
    SprintReviewCreateView, SprintReviewListView, MessageAttachmentDeleteView, MessageAttachmentUpdateView, \
    MessageAttachmentDetailView, MessageAttachmentCreateView, MessageAttachmentListView, ReactionDeleteView, \
    ReactionUpdateView, ReactionDetailView, ReactionCreateView, ReactionListView, WebhookDeleteView, WebhookUpdateView, \
    WebhookDetailView, WebhookCreateView, WebhookListView, IntegrationDeleteView, IntegrationUpdateView, \
    IntegrationDetailView, IntegrationCreateView, IntegrationListView, WorkspaceInvitationAcceptView, \
    WorkspaceInvitationPublicAcceptView, \
    WorkspaceInvitationDeleteView, WorkspaceInvitationUpdateView, WorkspaceInvitationDetailView, \
    WorkspaceInvitationCreateView, WorkspaceInvitationListView, \
    WorkspaceInvitationResendView, WorkspaceInvitationRevokeView, \
    BoardColumnDeleteView, BoardColumnUpdateView, \
    BoardColumnDetailView, BoardColumnCreateView, BoardColumnListView, RoadmapItemDeleteView, RoadmapItemUpdateView, \
    RoadmapItemDetailView, RoadmapItemCreateView, RoadmapItemListView, RoadmapArchiveView, RoadmapDeleteView, \
    RoadmapUpdateView, RoadmapDetailView, RoadmapCreateView, RoadmapListView, ReleaseArchiveView, ReleaseDeleteView, \
    ReleaseUpdateView, ReleaseDetailView, ReleaseCreateView, ReleaseListView, MilestoneTaskDeleteView, \
    MilestoneTaskUpdateView, MilestoneTaskDetailView, MilestoneTaskCreateView, MilestoneTaskListView, \
    MilestoneArchiveView, MilestoneDeleteView, MilestoneUpdateView, MilestoneDetailView, MilestoneCreateView, \
    MilestoneListView, ChecklistItemDeleteView, ChecklistItemUpdateView, ChecklistItemDetailView, \
    ChecklistItemCreateView, ChecklistItemListView, TaskChecklistDeleteView, TaskChecklistUpdateView, \
    TaskChecklistDetailView, TaskChecklistCreateView, TaskChecklistListView, TaskDependencyDeleteView, \
    TaskDependencyUpdateView, TaskDependencyDetailView, TaskDependencyCreateView, TaskDependencyListView, \
    ProjectLabelDeleteView, ProjectLabelUpdateView, ProjectLabelDetailView, ProjectLabelCreateView, \
    ProjectLabelListView, TaskLabelDeleteView, TaskLabelUpdateView, TaskLabelDetailView, TaskLabelCreateView, \
    TaskLabelListView, LabelDeleteView, LabelUpdateView, LabelDetailView, LabelCreateView, LabelListView, \
    UserPreferenceDeleteView, UserPreferenceUpdateView, UserPreferenceDetailView, UserPreferenceCreateView, \
    UserPreferenceListView, DashboardSnapshotDeleteView, DashboardSnapshotUpdateView, DashboardSnapshotDetailView, \
    DashboardSnapshotCreateView, DashboardSnapshotListView, TimesheetEntryDeleteView, TimesheetEntryUpdateView, \
    TimesheetEntryDetailView, TimesheetEntryCreateView, TimesheetEntryListView, \
    TimesheetCalendarView, TimesheetCalendarSaveView, TimesheetWeekValidateView, \
    MessageDeleteView, MessageUpdateView, \
    MessageDetailView, MessageCreateView, MessageListView, ChannelMembershipDeleteView, ChannelMembershipUpdateView, \
    ChannelMembershipDetailView, ChannelMembershipCreateView, ChannelMembershipListView, DirectChannelDeleteView, \
    DirectChannelUpdateView, DirectChannelDetailView, DirectChannelCreateView, DirectChannelListView, \
    ActivityLogDeleteView, ActivityLogUpdateView, ActivityLogDetailView, ActivityLogCreateView, ActivityLogListView, \
    NotificationMarkAllReadView, NotificationMarkReadView, NotificationDeleteView, NotificationUpdateView, \
    NotificationDetailView, NotificationCreateView, NotificationListView, AInsightDismissView, AInsightDeleteView, \
    AInsightUpdateView, AInsightDetailView, AInsightCreateView, AInsightListView, RiskArchiveView, RiskDeleteView, \
    RiskUpdateView, RiskDetailView, RiskCreateView, RiskListView, PullRequestDeleteView, PullRequestUpdateView, \
    PullRequestDetailView, PullRequestCreateView, PullRequestListView, TaskAttachmentDeleteView, \
    TaskAttachmentUpdateView, TaskAttachmentDetailView, TaskAttachmentCreateView, TaskAttachmentListView, \
    TaskCommentDeleteView, TaskCommentUpdateView, TaskCommentDetailView, TaskCommentCreateView, TaskCommentListView, \
    TaskAssignmentDeleteView, TaskAssignmentUpdateView, TaskAssignmentDetailView, TaskAssignmentCreateView, \
    TaskAssignmentListView, TaskMarkDoneView, TaskMoveView, TaskArchiveView, TaskDeleteView, TaskUpdateView, \
    TaskExtendView, TaskMarkExpiredView, \
    TaskDetailView, TaskCreateView, TaskListView, BacklogItemArchiveView, BacklogItemDeleteView, BacklogItemUpdateView, \
    BacklogItemDetailView, BacklogItemCreateView, BacklogItemListView, SprintMetricDeleteView, SprintMetricUpdateView, \
    SprintMetricDetailView, SprintMetricCreateView, SprintMetricListView, SprintArchiveView, SprintDeleteView, \
    SprintUpdateView, SprintDetailView, SprintCreateView, SprintListView, ProjectMemberDeleteView, \
    ProjectMemberUpdateView, ProjectMemberDetailView, ProjectMemberCreateView, ProjectMemberListView, \
    ProjectArchiveView, ProjectDeleteView, ProjectUpdateView, ProjectDetailView, ProjectCreateView, ProjectListView, \
    TeamMembershipDeleteView, TeamMembershipUpdateView, TeamMembershipDetailView, TeamMembershipCreateView, \
    TeamMembershipPasswordResetView, \
    TeamMembershipListView, TeamArchiveView, TeamDeleteView, TeamUpdateView, TeamDetailView, TeamCreateView, \
    TeamListView, WorkspaceArchiveView, WorkspaceDeleteView, ProjectBudgetExportExcelView, sprint_status_update, \
    task_status_update, roadmap_item_shift_dates, AInsightDashboardView, TaskToggleFlagView, TaskQuickCommentView, \
    TaskQuickStatusView, TaskQuickAssignView, ProfileDetailView, ProfileUpdateView, ProfilePasswordChangeView, \
    TaskQuickAttachmentView, TaskKanbanMoveView, ProjectDocumentImportListView, ProjectDocumentImportCreateView, \
    ProjectDocumentImportDetailView
from project.views_budget import ProjectBudgetCreateView, ProjectBudgetDetailView, ProjectEstimateLineCreateView, \
    ProjectRevenueCreateView, GenerateEstimateLinesFromTasksView, ProjectExpenseCreateView, ProjectBudgetUpdateView, \
    RecalculateProjectBudgetView, ProjectExpenseRejectView, ProjectExpenseApproveLevel2View, \
    ProjectExpenseApproveLevel1View, ProjectExpenseUpdateView, ProjectExpenseDetailView, ProjectExpenseListView
from project.views_my_day import MyDayView  # Phase 1 — PR7
from project.views_spa import root_entry
from project.views_chat import ChatView  # Chat unifié

app_name = "project"

# Messagerie : les canaux / memberships / messages / réactions / pièces jointes
# ne sont plus administrables depuis l'UI — tout passe par /chat/ (Messenger).
from django.views.generic import RedirectView as _RedirectView  # noqa: E402

_MESSENGER_REDIRECT = _RedirectView.as_view(url="/chat/", query_string=False)

urlpatterns = [
    path('devflo/admin/back', admin.site.urls),
    # Gestion des adresses allauth remplacée par le profil : cette page permettait de rendre
    # principale une adresse non vérifiée (compte sans adresse vérifiée).
    path("accounts/email/", _RedirectView.as_view(pattern_name="profile_detail"), name="account_email"),
    path('accounts/', include('allauth.urls')),
    # Formulaire public de signalement (ticketing, sans connexion) : /support/app/<slug>/
    path("support/app/<slug:slug>/", support_public_form, name="support_public_form"),
    # Suivi public d'une demande reçue par e-mail (référence + code de l'accusé de réception)
    path("support/suivi/", support_email_tracking, name="support_email_tracking"),
    # path("", HomeView.as_view(), name="home"),
    path("", root_entry, name="dashboard"),  # React (/app/) ou tableau de bord historique
    path("dashboard/classic/", DashboardView.as_view(), name="dashboard_classic"),

    # Phase 1 — Mes actions du jour (PR7)
    path("my-day/", MyDayView.as_view(), name="my_day"),

    # Chat collaborateurs unifié (DM + groupes)
    path("chat/", ChatView.as_view(), name="chat"),

    path("profile/", ProfileDetailView.as_view(), name="profile_detail"),
    path("profile/update/", ProfileUpdateView.as_view(), name="profile_update"),
    path("profile/password/", ProfilePasswordChangeView.as_view(), name="profile_password_change"),

    path("workspaces/", WorkspaceListView.as_view(), name="workspace_list"),
    path("workspaces/create/", WorkspaceCreateView.as_view(), name="workspace_create"),
    path("workspaces/<int:pk>/", WorkspaceDetailView.as_view(), name="workspace_detail"),
    path("workspaces/<int:pk>/update/", WorkspaceUpdateView.as_view(), name="workspace_update"),
    path("workspaces/<int:pk>/delete/", WorkspaceDeleteView.as_view(), name="workspace_delete"),
    path("workspaces/<int:pk>/archive/", WorkspaceArchiveView.as_view(), name="workspace_archive"),

    path("teams/", TeamListView.as_view(), name="team_list"),
    path("teams/create/", TeamCreateView.as_view(), name="team_create"),
    path("teams/<int:pk>/", TeamDetailView.as_view(), name="team_detail"),
    path("teams/<int:pk>/update/", TeamUpdateView.as_view(), name="team_update"),
    path("teams/<int:pk>/delete/", TeamDeleteView.as_view(), name="team_delete"),
    path("teams/<int:pk>/archive/", TeamArchiveView.as_view(), name="team_archive"),

    path("team-memberships/", TeamMembershipListView.as_view(), name="team_membership_list"),
    path("team-memberships/create/", TeamMembershipCreateView.as_view(), name="team_membership_create"),
    path("team-memberships/<int:pk>/", TeamMembershipDetailView.as_view(), name="team_membership_detail"),
    path("team-memberships/<int:pk>/update/", TeamMembershipUpdateView.as_view(), name="team_membership_update"),
    path("team-memberships/<int:pk>/delete/", TeamMembershipDeleteView.as_view(), name="team_membership_delete"),
    path("team-memberships/<int:pk>/password-reset/", TeamMembershipPasswordResetView.as_view(),
         name="team_membership_password_reset"),

    path("projects/", ProjectListView.as_view(), name="project_list"),
    path("projects/<int:pk>/budget/export-excel/", ProjectBudgetExportExcelView.as_view(),
         name="project_budget_export_excel", ),
    path("projects/create/", ProjectCreateView.as_view(), name="project_create"),
    path("projects/<int:pk>/", ProjectDetailView.as_view(), name="project_detail"),
    path("projects/<int:pk>/update/", ProjectUpdateView.as_view(), name="project_update"),
    path("projects/<int:pk>/delete/", ProjectDeleteView.as_view(), name="project_delete"),
    path("projects/<int:pk>/archive/", ProjectArchiveView.as_view(), name="project_archive"),



    path("project-budgets/create/", ProjectBudgetCreateView.as_view(), name="project_budget_create"),
    path("project-budgets/<int:pk>/update/", ProjectBudgetUpdateView.as_view(), name="project_budget_update"),
    path("project-budgets/<int:pk>/", ProjectBudgetDetailView.as_view(), name="project_budget_detail"),

    path("project-estimate-lines/create/", ProjectEstimateLineCreateView.as_view(),
         name="project_estimate_line_create"),
    path("project-revenues/create/", ProjectRevenueCreateView.as_view(), name="project_revenue_create"),
    path("project-expenses/create/", ProjectExpenseCreateView.as_view(), name="project_expense_create"),
    path("project-expenses/", ProjectExpenseListView.as_view(), name="project_expense_list"),
    path("project-expenses/<int:pk>/", ProjectExpenseDetailView.as_view(), name="project_expense_detail"),
    path("project-expenses/<int:pk>/update/", ProjectExpenseUpdateView.as_view(), name="project_expense_update"),

    path("project-expenses/<int:pk>/approve-level1/", ProjectExpenseApproveLevel1View.as_view(),
         name="project_expense_approve_level1"),
    path("project-expenses/<int:pk>/approve-level2/", ProjectExpenseApproveLevel2View.as_view(),
         name="project_expense_approve_level2"),
    path("project-expenses/<int:pk>/reject/", ProjectExpenseRejectView.as_view(), name="project_expense_reject"),

    path("projects/<int:project_id>/generate-estimates/", GenerateEstimateLinesFromTasksView.as_view(),
         name="project_generate_estimates"),
    path("projects/<int:project_id>/recalculate-budget/", RecalculateProjectBudgetView.as_view(),
         name="project_recalculate_budget"),
    path("project-members/", ProjectMemberListView.as_view(), name="project_member_list"),
    path("project-members/create/", ProjectMemberCreateView.as_view(), name="project_member_create"),
    path("project-members/<int:pk>/", ProjectMemberDetailView.as_view(), name="project_member_detail"),
    path("project-members/<int:pk>/update/", ProjectMemberUpdateView.as_view(), name="project_member_update"),
    path("project-members/<int:pk>/delete/", ProjectMemberDeleteView.as_view(), name="project_member_delete"),
    path("sprints/status/update/", sprint_status_update, name="sprint_status_update"),
    path("tasks/status/update/", task_status_update, name="task_status_update"),

    path("sprints/", SprintListView.as_view(), name="sprint_list"),
    path("sprints/create/", SprintCreateView.as_view(), name="sprint_create"),
    path("sprints/<int:pk>/", SprintDetailView.as_view(), name="sprint_detail"),
    path("sprints/<int:pk>/update/", SprintUpdateView.as_view(), name="sprint_update"),
    path("sprints/<int:pk>/delete/", SprintDeleteView.as_view(), name="sprint_delete"),
    path("sprints/<int:pk>/archive/", SprintArchiveView.as_view(), name="sprint_archive"),

    path("sprint-metrics/", SprintMetricListView.as_view(), name="sprint_metric_list"),
    path("sprint-metrics/create/", SprintMetricCreateView.as_view(), name="sprint_metric_create"),
    path("sprint-metrics/<int:pk>/", SprintMetricDetailView.as_view(), name="sprint_metric_detail"),
    path("sprint-metrics/<int:pk>/update/", SprintMetricUpdateView.as_view(), name="sprint_metric_update"),
    path("sprint-metrics/<int:pk>/delete/", SprintMetricDeleteView.as_view(), name="sprint_metric_delete"),

    path("backlog-items/", BacklogItemListView.as_view(), name="backlog_item_list"),
    path("backlog-items/create/", BacklogItemCreateView.as_view(), name="backlog_item_create"),
    path("backlog-items/<int:pk>/", BacklogItemDetailView.as_view(), name="backlog_item_detail"),
    path("backlog-items/<int:pk>/update/", BacklogItemUpdateView.as_view(), name="backlog_item_update"),
    path("backlog-items/<int:pk>/delete/", BacklogItemDeleteView.as_view(), name="backlog_item_delete"),
    path("backlog-items/<int:pk>/archive/", BacklogItemArchiveView.as_view(), name="backlog_item_archive"),
    path("tasks/<int:pk>/quick-status/", TaskQuickStatusView.as_view(), name="task_quick_status"),
    path("tasks/<int:pk>/toggle-flag/", TaskToggleFlagView.as_view(), name="task_toggle_flag"),

    path("tasks/<int:pk>/quick-assign/", TaskQuickAssignView.as_view(), name="task_quick_assign"),
    path("tasks/<int:pk>/quick-comment/", TaskQuickCommentView.as_view(), name="task_quick_comment"),
    path("tasks/<int:pk>/quick-attachment/", TaskQuickAttachmentView.as_view(), name="task_quick_attachment"),
    path("tasks/<int:pk>/move/", TaskKanbanMoveView.as_view(), name="task_kanban_move"),
    path("tasks/", TaskListView.as_view(), name="task_list"),
    path("tasks/create/", TaskCreateView.as_view(), name="task_create"),
    path("tasks/<int:pk>/", TaskDetailView.as_view(), name="task_detail"),
    path("tasks/<int:pk>/update/", TaskUpdateView.as_view(), name="task_update"),
    path("tasks/<int:pk>/delete/", TaskDeleteView.as_view(), name="task_delete"),
    path("tasks/<int:pk>/archive/", TaskArchiveView.as_view(), name="task_archive"),
    path("tasks/<int:pk>/move/", TaskMoveView.as_view(), name="task_move"),
    path("tasks/<int:pk>/mark-done/", TaskMarkDoneView.as_view(), name="task_mark_done"),
    path("tasks/<int:pk>/extend/", TaskExtendView.as_view(), name="task_extend"),
    path("tasks/<int:pk>/mark-expired/", TaskMarkExpiredView.as_view(), name="task_mark_expired"),

    path("task-assignments/", TaskAssignmentListView.as_view(), name="task_assignment_list"),
    path("task-assignments/create/", TaskAssignmentCreateView.as_view(), name="task_assignment_create"),
    path("task-assignments/<int:pk>/", TaskAssignmentDetailView.as_view(), name="task_assignment_detail"),
    path("task-assignments/<int:pk>/update/", TaskAssignmentUpdateView.as_view(), name="task_assignment_update"),
    path("task-assignments/<int:pk>/delete/", TaskAssignmentDeleteView.as_view(), name="task_assignment_delete"),

    path("task-comments/", TaskCommentListView.as_view(), name="task_comment_list"),
    path("task-comments/create/", TaskCommentCreateView.as_view(), name="task_comment_create"),
    path("task-comments/<int:pk>/", TaskCommentDetailView.as_view(), name="task_comment_detail"),
    path("task-comments/<int:pk>/update/", TaskCommentUpdateView.as_view(), name="task_comment_update"),
    path("task-comments/<int:pk>/delete/", TaskCommentDeleteView.as_view(), name="task_comment_delete"),

    path("task-attachments/", TaskAttachmentListView.as_view(), name="task_attachment_list"),
    path("task-attachments/create/", TaskAttachmentCreateView.as_view(), name="task_attachment_create"),
    path("task-attachments/<int:pk>/", TaskAttachmentDetailView.as_view(), name="task_attachment_detail"),
    path("task-attachments/<int:pk>/update/", TaskAttachmentUpdateView.as_view(), name="task_attachment_update"),
    path("task-attachments/<int:pk>/delete/", TaskAttachmentDeleteView.as_view(), name="task_attachment_delete"),

    path("pull-requests/", PullRequestListView.as_view(), name="pull_request_list"),
    path("pull-requests/create/", PullRequestCreateView.as_view(), name="pull_request_create"),
    path("pull-requests/<int:pk>/", PullRequestDetailView.as_view(), name="pull_request_detail"),
    path("pull-requests/<int:pk>/update/", PullRequestUpdateView.as_view(), name="pull_request_update"),
    path("pull-requests/<int:pk>/delete/", PullRequestDeleteView.as_view(), name="pull_request_delete"),

    path("risks/", RiskListView.as_view(), name="risk_list"),
    path("risks/create/", RiskCreateView.as_view(), name="risk_create"),
    path("risks/<int:pk>/", RiskDetailView.as_view(), name="risk_detail"),
    path("risks/<int:pk>/update/", RiskUpdateView.as_view(), name="risk_update"),
    path("risks/<int:pk>/delete/", RiskDeleteView.as_view(), name="risk_delete"),
    path("risks/<int:pk>/archive/", RiskArchiveView.as_view(), name="risk_archive"),

    path("ai-insights/dashboard/", AInsightDashboardView.as_view(), name="ai_insight_dashboard"),
    path("ai-insights/", AInsightListView.as_view(), name="ai_insight_list"),
    path("ai-insights/create/", AInsightCreateView.as_view(), name="ai_insight_create"),
    path("ai-insights/<int:pk>/", AInsightDetailView.as_view(), name="ai_insight_detail"),
    path("ai-insights/<int:pk>/update/", AInsightUpdateView.as_view(), name="ai_insight_update"),
    path("ai-insights/<int:pk>/delete/", AInsightDeleteView.as_view(), name="ai_insight_delete"),
    path("ai-insights/<int:pk>/dismiss/", AInsightDismissView.as_view(), name="ai_insight_dismiss"),

    path("notifications/", NotificationListView.as_view(), name="notification_list"),
    path("notifications/create/", NotificationCreateView.as_view(), name="notification_create"),
    path("notifications/<int:pk>/", NotificationDetailView.as_view(), name="notification_detail"),
    path("notifications/<int:pk>/update/", NotificationUpdateView.as_view(), name="notification_update"),
    path("notifications/<int:pk>/delete/", NotificationDeleteView.as_view(), name="notification_delete"),
    path("notifications/<int:pk>/mark-read/", NotificationMarkReadView.as_view(), name="notification_mark_read"),
    path("notifications/mark-all-read/", NotificationMarkAllReadView.as_view(), name="notification_mark_all_read"),

    path("activity-logs/", ActivityLogListView.as_view(), name="activity_log_list"),
    path("activity-logs/create/", ActivityLogCreateView.as_view(), name="activity_log_create"),
    path("activity-logs/<int:pk>/", ActivityLogDetailView.as_view(), name="activity_log_detail"),
    path("activity-logs/<int:pk>/update/", ActivityLogUpdateView.as_view(), name="activity_log_update"),
    path("activity-logs/<int:pk>/delete/", ActivityLogDeleteView.as_view(), name="activity_log_delete"),

    path("channels/<int:pk>/", channel_chat_page, name="channel_chat_page"),  # → /chat/?channel=<pk>

    path("channels/panel/", channel_panel_data, name="channel_panel_data"),
    path("channels/<int:pk>/panel/", channel_panel_detail, name="channel_panel_detail"),
    path("channels/<int:pk>/messages/send/", channel_send_message, name="channel_send_message"),
    path("channels/", _MESSENGER_REDIRECT, name="direct_channel_list"),
    path("channels/create/", _MESSENGER_REDIRECT, name="direct_channel_create"),
    path("channels/<int:pk>/", _MESSENGER_REDIRECT, name="direct_channel_detail"),
    path("channels/<int:pk>/update/", _MESSENGER_REDIRECT, name="direct_channel_update"),
    path("channels/<int:pk>/delete/", _MESSENGER_REDIRECT, name="direct_channel_delete"),

    path("channel-memberships/", _MESSENGER_REDIRECT, name="channel_membership_list"),
    path("channel-memberships/create/", _MESSENGER_REDIRECT, name="channel_membership_create"),
    path("channel-memberships/<int:pk>/", _MESSENGER_REDIRECT, name="channel_membership_detail"),
    path("channel-memberships/<int:pk>/update/", _MESSENGER_REDIRECT,
         name="channel_membership_update"),
    path("channel-memberships/<int:pk>/delete/", _MESSENGER_REDIRECT,
         name="channel_membership_delete"),

    path("messages/", _MESSENGER_REDIRECT, name="message_list"),
    path("messages/create/", _MESSENGER_REDIRECT, name="message_create"),
    path("messages/<int:pk>/", _MESSENGER_REDIRECT, name="message_detail"),
    path("messages/<int:pk>/update/", _MESSENGER_REDIRECT, name="message_update"),
    path("messages/<int:pk>/delete/", _MESSENGER_REDIRECT, name="message_delete"),

    path("timesheets/", TimesheetCalendarView.as_view(), name="timesheet_calendar"),
    path("timesheets/list/", TimesheetEntryListView.as_view(), name="timesheet_entry_list"),
    path("timesheets/calendar/save/", TimesheetCalendarSaveView.as_view(), name="timesheet_calendar_save"),
    path("timesheets/week/validate/", TimesheetWeekValidateView.as_view(), name="timesheet_week_validate"),
    path("timesheets/create/", TimesheetEntryCreateView.as_view(), name="timesheet_entry_create"),
    path("timesheets/<int:pk>/", TimesheetEntryDetailView.as_view(), name="timesheet_entry_detail"),
    path("timesheets/<int:pk>/update/", TimesheetEntryUpdateView.as_view(), name="timesheet_entry_update"),
    path("timesheets/<int:pk>/delete/", TimesheetEntryDeleteView.as_view(), name="timesheet_entry_delete"),

    path("dashboard-snapshots/", DashboardSnapshotListView.as_view(), name="dashboard_snapshot_list"),
    path("dashboard-snapshots/create/", DashboardSnapshotCreateView.as_view(), name="dashboard_snapshot_create"),
    path("dashboard-snapshots/<int:pk>/", DashboardSnapshotDetailView.as_view(), name="dashboard_snapshot_detail"),
    path("dashboard-snapshots/<int:pk>/update/", DashboardSnapshotUpdateView.as_view(),
         name="dashboard_snapshot_update"),
    path("dashboard-snapshots/<int:pk>/delete/", DashboardSnapshotDeleteView.as_view(),
         name="dashboard_snapshot_delete"),

    path("user-preferences/", UserPreferenceListView.as_view(), name="user_preference_list"),
    path("user-preferences/create/", UserPreferenceCreateView.as_view(), name="user_preference_create"),
    path("user-preferences/<int:pk>/", UserPreferenceDetailView.as_view(), name="user_preference_detail"),
    path("user-preferences/<int:pk>/update/", UserPreferenceUpdateView.as_view(), name="user_preference_update"),
    path("user-preferences/<int:pk>/delete/", UserPreferenceDeleteView.as_view(), name="user_preference_delete"),

    path("labels/", LabelListView.as_view(), name="label_list"),
    path("labels/create/", LabelCreateView.as_view(), name="label_create"),
    path("labels/<int:pk>/", LabelDetailView.as_view(), name="label_detail"),
    path("labels/<int:pk>/update/", LabelUpdateView.as_view(), name="label_update"),
    path("labels/<int:pk>/delete/", LabelDeleteView.as_view(), name="label_delete"),

    path("task-labels/", TaskLabelListView.as_view(), name="task_label_list"),
    path("task-labels/create/", TaskLabelCreateView.as_view(), name="task_label_create"),
    path("task-labels/<int:pk>/", TaskLabelDetailView.as_view(), name="task_label_detail"),
    path("task-labels/<int:pk>/update/", TaskLabelUpdateView.as_view(), name="task_label_update"),
    path("task-labels/<int:pk>/delete/", TaskLabelDeleteView.as_view(), name="task_label_delete"),

    path("project-labels/", ProjectLabelListView.as_view(), name="project_label_list"),
    path("project-labels/create/", ProjectLabelCreateView.as_view(), name="project_label_create"),
    path("project-labels/<int:pk>/", ProjectLabelDetailView.as_view(), name="project_label_detail"),
    path("project-labels/<int:pk>/update/", ProjectLabelUpdateView.as_view(), name="project_label_update"),
    path("project-labels/<int:pk>/delete/", ProjectLabelDeleteView.as_view(), name="project_label_delete"),
    path("project-imports/", ProjectDocumentImportListView.as_view(), name="project_document_import_list"),

    path("project-imports/create/", ProjectDocumentImportCreateView.as_view(), name="project_document_import_create"),

    path("project-imports/<int:pk>/", ProjectDocumentImportDetailView.as_view(), name="project_document_import_detail"),
    path("task-dependencies/", TaskDependencyListView.as_view(), name="task_dependency_list"),
    path("task-dependencies/create/", TaskDependencyCreateView.as_view(), name="task_dependency_create"),
    path("task-dependencies/<int:pk>/", TaskDependencyDetailView.as_view(), name="task_dependency_detail"),
    path("task-dependencies/<int:pk>/update/", TaskDependencyUpdateView.as_view(), name="task_dependency_update"),
    path("task-dependencies/<int:pk>/delete/", TaskDependencyDeleteView.as_view(), name="task_dependency_delete"),

    path("task-checklists/", TaskChecklistListView.as_view(), name="task_checklist_list"),
    path("task-checklists/create/", TaskChecklistCreateView.as_view(), name="task_checklist_create"),
    path("task-checklists/<int:pk>/", TaskChecklistDetailView.as_view(), name="task_checklist_detail"),
    path("task-checklists/<int:pk>/update/", TaskChecklistUpdateView.as_view(), name="task_checklist_update"),
    path("task-checklists/<int:pk>/delete/", TaskChecklistDeleteView.as_view(), name="task_checklist_delete"),

    path("checklist-items/", ChecklistItemListView.as_view(), name="checklist_item_list"),
    path("checklist-items/create/", ChecklistItemCreateView.as_view(), name="checklist_item_create"),
    path("checklist-items/<int:pk>/", ChecklistItemDetailView.as_view(), name="checklist_item_detail"),
    path("checklist-items/<int:pk>/update/", ChecklistItemUpdateView.as_view(), name="checklist_item_update"),
    path("checklist-items/<int:pk>/delete/", ChecklistItemDeleteView.as_view(), name="checklist_item_delete"),

    path("milestones/", MilestoneListView.as_view(), name="milestone_list"),
    path("milestones/create/", MilestoneCreateView.as_view(), name="milestone_create"),
    path("milestones/<int:pk>/", MilestoneDetailView.as_view(), name="milestone_detail"),
    path("milestones/<int:pk>/update/", MilestoneUpdateView.as_view(), name="milestone_update"),
    path("milestones/<int:pk>/delete/", MilestoneDeleteView.as_view(), name="milestone_delete"),
    path("milestones/<int:pk>/archive/", MilestoneArchiveView.as_view(), name="milestone_archive"),

    path("milestone-tasks/", MilestoneTaskListView.as_view(), name="milestone_task_list"),
    path("milestone-tasks/create/", MilestoneTaskCreateView.as_view(), name="milestone_task_create"),
    path("milestone-tasks/<int:pk>/", MilestoneTaskDetailView.as_view(), name="milestone_task_detail"),
    path("milestone-tasks/update/<int:pk>", MilestoneTaskUpdateView.as_view(), name="milestone_task_update"),
    path("milestone-tasks/<int:pk>/delete/", MilestoneTaskDeleteView.as_view(), name="milestone_task_delete"),

    path("releases/", ReleaseListView.as_view(), name="release_list"),
    path("releases/create/", ReleaseCreateView.as_view(), name="release_create"),
    path("releases/<int:pk>/", ReleaseDetailView.as_view(), name="release_detail"),
    path("releases/<int:pk>/update/", ReleaseUpdateView.as_view(), name="release_update"),
    path("releases/<int:pk>/delete/", ReleaseDeleteView.as_view(), name="release_delete"),
    path("releases/<int:pk>/archive/", ReleaseArchiveView.as_view(), name="release_archive"),

    path(
        "roadmap-items/shift-dates/",
        roadmap_item_shift_dates,
        name="roadmap_item_shift_dates",
    ),
    path("roadmaps/", RoadmapListView.as_view(), name="roadmap_list"),
    path("roadmaps/create/", RoadmapCreateView.as_view(), name="roadmap_create"),
    path("roadmaps/<int:pk>/", RoadmapDetailView.as_view(), name="roadmap_detail"),
    path("roadmaps/<int:pk>/update/", RoadmapUpdateView.as_view(), name="roadmap_update"),
    path("roadmaps/<int:pk>/delete/", RoadmapDeleteView.as_view(), name="roadmap_delete"),
    path("roadmaps/<int:pk>/archive/", RoadmapArchiveView.as_view(), name="roadmap_archive"),

    path("roadmap-items/", RoadmapItemListView.as_view(), name="roadmap_item_list"),
    path("roadmap-items/create/", RoadmapItemCreateView.as_view(), name="roadmap_item_create"),
    path("roadmap-items/<int:pk>/", RoadmapItemDetailView.as_view(), name="roadmap_item_detail"),
    path("roadmap-items/<int:pk>/update/", RoadmapItemUpdateView.as_view(), name="roadmap_item_update"),
    path("roadmap-items/<int:pk>/delete/", RoadmapItemDeleteView.as_view(), name="roadmap_item_delete"),

    path("board-columns/", BoardColumnListView.as_view(), name="board_column_list"),
    path("board-columns/create/", BoardColumnCreateView.as_view(), name="board_column_create"),
    path("board-columns/<int:pk>/", BoardColumnDetailView.as_view(), name="board_column_detail"),
    path("board-columns/<int:pk>/update/", BoardColumnUpdateView.as_view(), name="board_column_update"),
    path("board-columns/<int:pk>/delete/", BoardColumnDeleteView.as_view(), name="board_column_delete"),

    path("workspace-invitations/", WorkspaceInvitationListView.as_view(), name="workspace_invitation_list"),
    path("workspace-invitations/create/", WorkspaceInvitationCreateView.as_view(), name="workspace_invitation_create"),
    path("workspace-invitations/<int:pk>/", WorkspaceInvitationDetailView.as_view(),
         name="workspace_invitation_detail"),
    path("workspace-invitations/<int:pk>/update/", WorkspaceInvitationUpdateView.as_view(),
         name="workspace_invitation_update"),
    path("workspace-invitations/<int:pk>/delete/", WorkspaceInvitationDeleteView.as_view(),
         name="workspace_invitation_delete"),
    path("workspace-invitations/<int:pk>/accept/", WorkspaceInvitationAcceptView.as_view(),
         name="workspace_invitation_accept"),
    path("workspace-invitations/<int:pk>/resend/", WorkspaceInvitationResendView.as_view(),
         name="workspace_invitation_resend"),
    path("workspace-invitations/<int:pk>/revoke/", WorkspaceInvitationRevokeView.as_view(),
         name="workspace_invitation_revoke"),
    path("invitations/<str:token>/", WorkspaceInvitationPublicAcceptView.as_view(),
         name="workspace_invitation_public_accept"),

    path("integrations/", IntegrationListView.as_view(), name="integration_list"),
    path("integrations/create/", IntegrationCreateView.as_view(), name="integration_create"),
    path("integrations/<int:pk>/", IntegrationDetailView.as_view(), name="integration_detail"),
    path("integrations/<int:pk>/update/", IntegrationUpdateView.as_view(), name="integration_update"),
    path("integrations/<int:pk>/delete/", IntegrationDeleteView.as_view(), name="integration_delete"),

    path("webhooks/", WebhookListView.as_view(), name="webhook_list"),
    path("webhooks/create/", WebhookCreateView.as_view(), name="webhook_create"),
    path("webhooks/<int:pk>/", WebhookDetailView.as_view(), name="webhook_detail"),
    path("webhooks/<int:pk>/update/", WebhookUpdateView.as_view(), name="webhook_update"),
    path("webhooks/<int:pk>/delete/", WebhookDeleteView.as_view(), name="webhook_delete"),

    path("reactions/", _MESSENGER_REDIRECT, name="reaction_list"),
    path("reactions/create/", _MESSENGER_REDIRECT, name="reaction_create"),
    path("reactions/<int:pk>/", _MESSENGER_REDIRECT, name="reaction_detail"),
    path("reactions/<int:pk>/update/", _MESSENGER_REDIRECT, name="reaction_update"),
    path("reactions/<int:pk>/delete/", _MESSENGER_REDIRECT, name="reaction_delete"),

    path("message-attachments/", _MESSENGER_REDIRECT, name="message_attachment_list"),
    path("message-attachments/create/", _MESSENGER_REDIRECT, name="message_attachment_create"),
    path("message-attachments/<int:pk>/", _MESSENGER_REDIRECT, name="message_attachment_detail"),
    path("message-attachments/<int:pk>/update/", _MESSENGER_REDIRECT,
         name="message_attachment_update"),
    path("message-attachments/<int:pk>/delete/", _MESSENGER_REDIRECT,
         name="message_attachment_delete"),

    path("sprint-reviews/", SprintReviewListView.as_view(), name="sprint_review_list"),
    path("sprint-reviews/create/", SprintReviewCreateView.as_view(), name="sprint_review_create"),
    path("sprint-reviews/<int:pk>/", SprintReviewDetailView.as_view(), name="sprint_review_detail"),
    path("sprint-reviews/<int:pk>/update/", SprintReviewUpdateView.as_view(), name="sprint_review_update"),
    path("sprint-reviews/<int:pk>/delete/", SprintReviewDeleteView.as_view(), name="sprint_review_delete"),

    path("sprint-retrospectives/", SprintRetrospectiveListView.as_view(), name="sprint_retrospective_list"),
    path("sprint-retrospectives/create/", SprintRetrospectiveCreateView.as_view(), name="sprint_retrospective_create"),
    path("sprint-retrospectives/<int:pk>/", SprintRetrospectiveDetailView.as_view(),
         name="sprint_retrospective_detail"),
    path("sprint-retrospectives/<int:pk>/update/", SprintRetrospectiveUpdateView.as_view(),
         name="sprint_retrospective_update"),
    path("sprint-retrospectives/<int:pk>/delete/", SprintRetrospectiveDeleteView.as_view(),
         name="sprint_retrospective_delete"),

    path("api-keys/", APIKeyListView.as_view(), name="api_key_list"),
    path("api-keys/create/", APIKeyCreateView.as_view(), name="api_key_create"),
    path("api-keys/<int:pk>/", APIKeyDetailView.as_view(), name="api_key_detail"),
    path("api-keys/<int:pk>/update/", APIKeyUpdateView.as_view(), name="api_key_update"),
    path("api-keys/<int:pk>/delete/", APIKeyDeleteView.as_view(), name="api_key_delete"),

    path("workspace-settings/", WorkspaceSettingsListView.as_view(), name="workspace_settings_list"),
    path("workspace-settings/create/", WorkspaceSettingsCreateView.as_view(), name="workspace_settings_create"),
    path("workspace-settings/<int:pk>/", WorkspaceSettingsDetailView.as_view(), name="workspace_settings_detail"),
    path("workspace-settings/<int:pk>/update/", WorkspaceSettingsUpdateView.as_view(),
         name="workspace_settings_update"),
    path("workspace-settings/<int:pk>/delete/", WorkspaceSettingsDeleteView.as_view(),
         name="workspace_settings_delete"),

    path("objectives/", ObjectiveListView.as_view(), name="objective_list"),
    path("objectives/create/", ObjectiveCreateView.as_view(), name="objective_create"),
    path("objectives/<int:pk>/", ObjectiveDetailView.as_view(), name="objective_detail"),
    path("objectives/<int:pk>/update/", ObjectiveUpdateView.as_view(), name="objective_update"),
    path("objectives/<int:pk>/delete/", ObjectiveDeleteView.as_view(), name="objective_delete"),
    path("objectives/<int:pk>/archive/", ObjectiveArchiveView.as_view(), name="objective_archive"),

    path("key-results/", KeyResultListView.as_view(), name="key_result_list"),
    path("key-results/create/", KeyResultCreateView.as_view(), name="key_result_create"),
    path("key-results/<int:pk>/", KeyResultDetailView.as_view(), name="key_result_detail"),
    path("key-results/<int:pk>/update/", KeyResultUpdateView.as_view(), name="key_result_update"),
    path("key-results/<int:pk>/delete/", KeyResultDeleteView.as_view(), name="key_result_delete"),

    # =====================================================================
    # API REST v1 (DRF + drf-spectacular)
    # =====================================================================
    path("api/v1/", include("project.api.urls")),
]

# Vues IA financières (HTML / JSON htmx) — import différé pour éviter les
# cycles d'import au démarrage.
from project.views_financial_ai import (  # noqa: E402
    ProjectBudgetForecastView,
    ProjectRiskAnalysisView,
    WorkspaceAllocationAdviceView,
    WorkspaceFinancialPortfolioView, WorkspaceAllocationAdviceTemplate,
)
from project.views_budget import RefreshProjectFinancialsView  # noqa: E402
from project.views import (  # noqa: E402  -- Facturation
    InvoiceClientListView, InvoiceClientCreateView, InvoiceClientDetailView,
    InvoiceClientUpdateView, InvoiceClientDeleteView,
    InvoiceListView, InvoiceCreateView, InvoiceDetailView,
    InvoiceUpdateView, InvoiceDeleteView, InvoicePrintView, InvoicePDFView,
    InvoiceDocxView,
    InvoiceIssueView, InvoiceMarkSentView, InvoiceCancelView,
    InvoicePaymentCreateView,
    InvoiceLineCreateView, InvoiceLineUpdateView, InvoiceLineDeleteView,
    InvoiceGenerateFromProjectView,
)
from project.views_meeting import (  # noqa: E402
    MeetingActionItemConvertToTaskView,
    MeetingActionItemCreateView,
    MeetingAIProcessView,
    ProjectMeetingCreateView,
    ProjectMeetingDeleteView,
    ProjectMeetingDetailView,
    ProjectMeetingListView,
    ProjectMeetingUpdateView,
    # PR-MEET-3
    MeetingSeriesListView,
    MeetingSeriesCreateView,
    MeetingSeriesDetailView,
    MeetingSeriesUpdateView,
    MeetingSeriesDeleteView,
    MeetingSeriesRegenerateView,
    MeetingReviewsSaveView,
    MeetingMinutesAISummaryView,
    MeetingMinutesDocxView,
    MeetingSendMinutesView,
    MeetingRSVPView,
    MeetingSelfPresentView,
    MeetingMarkAttendanceView,
    MeetingAgendaItemCreateView,
    MeetingAgendaItemUpdateView,
    MeetingAgendaItemDeleteView,
    MeetingAgendaReorderView,
)
from project.views_ai_genesis import (  # noqa: E402
    ProjectGenesisAPIView,
    ProjectGenesisView,
)
from project import views_recording as _recording_views  # noqa: E402
from project import views_methodology as _meth_views  # noqa: E402  # PR5-METHODO
from project import views_methodology_admin as _meth_admin  # noqa: E402  # PR20-21
from project import views_invoice_ajax as _inv_ajax  # noqa: E402  # PR-INV-AJAX
from project import views_meeting as _meeting_dashboard_view  # noqa: E402
from project.views_ai_chat import (  # noqa: E402
    AIChatCloseSessionView,
    AIChatHistoryView,
    AIChatSendView,
    AIChatWelcomeView,
)
from project.views_ai_proposal import (  # noqa: E402
    ProjectAIProposalApplyView,
    ProjectAIProposalDetailView,
    ProjectAIProposalItemEditView,
    ProjectAIProposalItemRejectView,
    ProjectAIProposalItemValidateView,
    ProjectAIProposalListView,
    ProjectAIProposalRegenerateView,
    ProjectAIProposalRejectView,
    ProjectAIProposalTriggerView,
    ProjectAIProposalStatusView,
    ProjectAIProposalValidateAllView,
    ProjectAIProposalsForProjectView,
)

urlpatterns += [
    path(
        "projects/<int:project_id>/financial-ai/forecast/",
        ProjectBudgetForecastView.as_view(),
        name="project_financial_ai_forecast",
    ),
    path(
        "projects/<int:project_id>/financial-ai/risks/",
        ProjectRiskAnalysisView.as_view(),
        name="project_financial_ai_risks",
    ),
    path(
        "workspaces/<int:workspace_id>/financial-ai/allocation/",
        WorkspaceAllocationAdviceView.as_view(),
        name="workspace_financial_ai_allocation",
    ),

    path(
        "workspaces/<int:workspace_id>/financial-ai/allocation/view/",
        WorkspaceAllocationAdviceTemplate.as_view(),
        name="workspace_financial_ai_allocation_template",
    ),
    path(
        "workspaces/<int:workspace_id>/financial-ai/portfolio/",
        WorkspaceFinancialPortfolioView.as_view(),
        name="workspace_financial_portfolio",
    ),
    path(
        "projects/<int:project_id>/refresh-financials/",
        RefreshProjectFinancialsView.as_view(),
        name="project_refresh_financials",
    ),

    # =====================================================================
    # Workflow ProjectAIProposal (auto-structuration projet)
    # =====================================================================
    path("ai-proposals/", ProjectAIProposalListView.as_view(), name="ai_proposal_list"),
    path("ai-proposals/<int:pk>/", ProjectAIProposalDetailView.as_view(), name="ai_proposal_detail"),
    path("ai-proposals/<int:pk>/regenerate/", ProjectAIProposalRegenerateView.as_view(), name="ai_proposal_regenerate"),
    path("ai-proposals/<int:pk>/validate-all/", ProjectAIProposalValidateAllView.as_view(),
         name="ai_proposal_validate_all"),
    path("ai-proposals/<int:pk>/reject/", ProjectAIProposalRejectView.as_view(), name="ai_proposal_reject"),
    path("ai-proposals/<int:pk>/apply/", ProjectAIProposalApplyView.as_view(), name="ai_proposal_apply"),
    path(
        "ai-proposals/<int:pk>/items/<int:item_pk>/validate/",
        ProjectAIProposalItemValidateView.as_view(),
        name="ai_proposal_item_validate",
    ),
    path(
        "ai-proposals/<int:pk>/items/<int:item_pk>/reject/",
        ProjectAIProposalItemRejectView.as_view(),
        name="ai_proposal_item_reject",
    ),
    path(
        "ai-proposals/<int:pk>/items/<int:item_pk>/edit/",
        ProjectAIProposalItemEditView.as_view(),
        name="ai_proposal_item_edit",
    ),
    path(
        "projects/<int:project_pk>/ai-proposals/",
        ProjectAIProposalsForProjectView.as_view(),
        name="project_ai_proposals",
    ),
    path(
        "projects/<int:project_pk>/ai-proposals/trigger/",
        ProjectAIProposalTriggerView.as_view(),
        name="project_ai_proposal_trigger",
    ),
    path(
        "projects/<int:project_pk>/ai-proposals/status/",
        ProjectAIProposalStatusView.as_view(),
        name="project_ai_proposal_status",
    ),

    # =====================================================================
    # DevFlow AI — Chat conversationnel (panneau latéral)
    # =====================================================================
    path("ai/chat/welcome/", AIChatWelcomeView.as_view(), name="ai_chat_welcome"),
    path("ai/chat/", AIChatSendView.as_view(), name="ai_chat_send"),
    path(
        "ai/chat/sessions/<int:session_id>/messages/",
        AIChatHistoryView.as_view(),
        name="ai_chat_history",
    ),
    path(
        "ai/chat/sessions/<int:session_id>/close/",
        AIChatCloseSessionView.as_view(),
        name="ai_chat_close",
    ),

    # =====================================================================
    # DevFlow Genesis — Créer un projet complet depuis un simple brief
    # =====================================================================
    path("ai/genesis/", ProjectGenesisView.as_view(), name="ai_project_genesis"),
    path("ai/genesis/api/", ProjectGenesisAPIView.as_view(), name="ai_project_genesis_api"),

    # =====================================================================
    # Module Réunions projet
    # =====================================================================
    path("meetings/dashboard/",
         _meeting_dashboard_view.MeetingDashboardView.as_view(),
         name="meeting_dashboard"),
    path("meetings/", ProjectMeetingListView.as_view(), name="meeting_list"),
    path("meetings/create/", ProjectMeetingCreateView.as_view(), name="meeting_create"),
    path("meetings/<int:pk>/", ProjectMeetingDetailView.as_view(), name="meeting_detail"),
    path("meetings/<int:pk>/update/", ProjectMeetingUpdateView.as_view(), name="meeting_update"),
    path("meetings/<int:pk>/delete/", ProjectMeetingDeleteView.as_view(), name="meeting_delete"),
    path(
        "meetings/<int:meeting_pk>/actions/create/",
        MeetingActionItemCreateView.as_view(),
        name="meeting_action_create",
    ),
    path(
        "meetings/actions/<int:item_pk>/convert-to-task/",
        MeetingActionItemConvertToTaskView.as_view(),
        name="meeting_action_convert_to_task",
    ),
    path(
        "meetings/<int:meeting_pk>/ai-process/",
        MeetingAIProcessView.as_view(),
        name="meeting_ai_process",
    ),

    # ─── PR-REC-3 : Enregistrement audio + transcription ──────────────
    path("meetings/<int:meeting_pk>/recordings/<int:recording_pk>/speakers/",
         _recording_views.SpeakerMappingView.as_view(),
         name="recording_speakers"),
    path("meetings/<int:meeting_pk>/recordings/<int:recording_pk>/summary/",
         _recording_views.RecordingSummaryView.as_view(),
         name="recording_summary"),
    path("recordings/<int:recording_pk>/status-fragment/",
         _recording_views.RecordingStatusFragmentView.as_view(),
         name="recording_status_fragment"),
    path("recordings/<int:recording_pk>/speaker-mapping/",
         _recording_views.SpeakerMappingPostView.as_view(),
         name="recording_speaker_mapping_post"),
    path("recordings/<int:recording_pk>/confirm-speakers/",
         _recording_views.ConfirmSpeakersView.as_view(),
         name="recording_confirm_speakers"),
    path("recordings/<int:recording_pk>/create-decisions/",
         _recording_views.CreateDecisionsView.as_view(),
         name="recording_create_decisions"),
    path("recordings/<int:recording_pk>/create-action-plans/",
         _recording_views.CreateActionPlansView.as_view(),
         name="recording_create_actions"),
    path("recordings/<int:recording_pk>/regenerate-summary/",
         _recording_views.RecordingRegenerateSummaryView.as_view(),
         name="recording_regenerate_summary"),
    path("recordings/<int:recording_pk>/delete/",
         _recording_views.RecordingDeleteView.as_view(),
         name="recording_delete"),
    # PR-MEET-EXPORT : Export d'un recording en Word / PDF / Email
    path("meetings/<int:meeting_pk>/recordings/<int:recording_pk>/minutes.docx",
         _recording_views.RecordingDocxView.as_view(),
         name="recording_minutes_docx"),
    path("meetings/<int:meeting_pk>/recordings/<int:recording_pk>/minutes.pdf",
         _recording_views.RecordingPdfView.as_view(),
         name="recording_minutes_pdf"),
    path("meetings/<int:meeting_pk>/recordings/<int:recording_pk>/send-minutes/",
         _recording_views.RecordingSendEmailView.as_view(),
         name="recording_send_minutes"),
    path("meetings/<int:meeting_pk>/recordings/",
         _recording_views.MeetingRecordingsListView.as_view(),
         name="meeting_recordings_list"),
    # API JSON
    path("api/v1/meetings/<int:meeting_pk>/recordings/upload/",
         _recording_views.api_upload_recording,
         name="api_recording_upload"),
    path("api/v1/recordings/<int:recording_pk>/status/",
         _recording_views.api_recording_status,
         name="api_recording_status"),
    # Stream audio (HMAC)
    path("meetings/<int:meeting_pk>/recordings/<int:recording_pk>/speakers/<str:speaker_label>/sample/",
         _recording_views.stream_speaker_sample,
         name="recording_stream_speaker_sample"),
    path("recordings/<int:recording_pk>/audio/",
         _recording_views.stream_recording_audio,
         name="recording_stream_audio"),

    # ─── PR-MEET-3 : Séries récurrentes ────────────────────────────────
    path("meetings/series/", MeetingSeriesListView.as_view(),
         name="meeting_series_list"),
    path("meetings/series/create/", MeetingSeriesCreateView.as_view(),
         name="meeting_series_create"),
    path("meetings/series/<int:pk>/", MeetingSeriesDetailView.as_view(),
         name="meeting_series_detail"),
    path("meetings/series/<int:pk>/update/", MeetingSeriesUpdateView.as_view(),
         name="meeting_series_update"),
    path("meetings/series/<int:pk>/delete/", MeetingSeriesDeleteView.as_view(),
         name="meeting_series_delete"),
    path("meetings/series/<int:pk>/regenerate/",
         MeetingSeriesRegenerateView.as_view(),
         name="meeting_series_regenerate"),

    # ─── PR-MEET-3 : Actions compte-rendu ──────────────────────────────
    path("meetings/<int:pk>/reviews/save/", MeetingReviewsSaveView.as_view(),
         name="meeting_reviews_save"),
    path("meetings/<int:pk>/ai-summary/", MeetingMinutesAISummaryView.as_view(),
         name="meeting_ai_summary"),
    path("meetings/<int:pk>/minutes.docx", MeetingMinutesDocxView.as_view(),
         name="meeting_minutes_docx"),
    path("meetings/<int:pk>/minutes.pdf",
         _meeting_dashboard_view.MeetingMinutesPDFView.as_view(),
         name="meeting_minutes_pdf"),
    path("meetings/decisions/",
         _meeting_dashboard_view.MeetingDecisionListView.as_view(),
         name="meeting_decisions_list"),
    path("recordings/<int:recording_pk>/convert-suggestion/",
         _meeting_dashboard_view.RecordingConvertSuggestionView.as_view(),
         name="recording_convert_suggestion"),
    path("meetings/<int:pk>/send-minutes/", MeetingSendMinutesView.as_view(),
         name="meeting_send_minutes"),

    # PR-MEET-RSVP : RSVP et présence
    path("meetings/<int:meeting_pk>/rsvp/",
         MeetingRSVPView.as_view(),
         name="meeting_rsvp"),
    path("meetings/<int:meeting_pk>/confirm-presence/",
         MeetingSelfPresentView.as_view(),
         name="meeting_confirm_presence"),
    path("meetings/<int:meeting_pk>/attendance/",
         MeetingMarkAttendanceView.as_view(),
         name="meeting_mark_attendance"),

    # PR-MEET-AGENDA-LIVE : CRUD ordre du jour
    path("meetings/<int:meeting_pk>/agenda/create/",
         MeetingAgendaItemCreateView.as_view(),
         name="meeting_agenda_create"),
    path("meetings/<int:meeting_pk>/agenda/<int:item_pk>/update/",
         MeetingAgendaItemUpdateView.as_view(),
         name="meeting_agenda_update"),
    path("meetings/<int:meeting_pk>/agenda/<int:item_pk>/delete/",
         MeetingAgendaItemDeleteView.as_view(),
         name="meeting_agenda_delete"),
    path("meetings/<int:meeting_pk>/agenda/reorder/",
         MeetingAgendaReorderView.as_view(),
         name="meeting_agenda_reorder"),

    # =====================================================================
    # Module Facturation
    # =====================================================================
    path("billing/clients/", InvoiceClientListView.as_view(), name="invoice_client_list"),
    path("billing/clients/create/", InvoiceClientCreateView.as_view(), name="invoice_client_create"),
    path("billing/clients/<int:pk>/", InvoiceClientDetailView.as_view(), name="invoice_client_detail"),
    path("billing/clients/<int:pk>/update/", InvoiceClientUpdateView.as_view(), name="invoice_client_update"),
    path("billing/clients/<int:pk>/delete/", InvoiceClientDeleteView.as_view(), name="invoice_client_delete"),

    path("billing/branding/", WorkspaceBrandingView.as_view(), name="workspace_branding"),
    path("billing/invoices/", InvoiceListView.as_view(), name="invoice_list"),
    path("billing/invoices/create/", InvoiceCreateView.as_view(), name="invoice_create"),
    path("billing/invoices/<int:pk>/", InvoiceDetailView.as_view(), name="invoice_detail"),
    path("billing/invoices/<int:pk>/update/", InvoiceUpdateView.as_view(), name="invoice_update"),
    path("billing/invoices/<int:pk>/delete/", InvoiceDeleteView.as_view(), name="invoice_delete"),
    path("billing/invoices/<int:pk>/print/", InvoicePrintView.as_view(), name="invoice_print"),
    path("billing/invoices/<int:pk>/pdf/", InvoicePDFView.as_view(), name="invoice_pdf"),
    path("billing/invoices/<int:pk>/docx/", InvoiceDocxView.as_view(), name="invoice_docx"),
    path("billing/invoices/<int:pk>/issue/", InvoiceIssueView.as_view(), name="invoice_issue"),
    path("billing/invoices/<int:pk>/mark-sent/", InvoiceMarkSentView.as_view(), name="invoice_mark_sent"),
    path("billing/invoices/<int:pk>/cancel/", InvoiceCancelView.as_view(), name="invoice_cancel"),
    path("billing/invoices/<int:pk>/payments/create/", InvoicePaymentCreateView.as_view(),
         name="invoice_payment_create"),

    path("billing/lines/create/", InvoiceLineCreateView.as_view(), name="invoice_line_create"),
    path("billing/lines/<int:pk>/update/", InvoiceLineUpdateView.as_view(), name="invoice_line_update"),
    path("billing/lines/<int:pk>/delete/", InvoiceLineDeleteView.as_view(), name="invoice_line_delete"),

    path("billing/projects/<int:project_pk>/generate/",
         InvoiceGenerateFromProjectView.as_view(), name="invoice_generate_from_project"),

    # ════════════════════════════════════════════════════════════════
    # PR5-PR8 + PR16-PR21 — Méthodologies (placées ICI car les imports
    # _meth_views / _meth_admin sont après le 1er urlpatterns)
    # ════════════════════════════════════════════════════════════════
    path("projects/<int:pk>/dashboard/",
         _meth_views.ProjectMethodologyDashboardView.as_view(),
         name="project_methodology_dashboard"),
    path("projects/<int:pk>/scrum/",
         _meth_views.ProjectScrumWorkspaceView.as_view(),
         name="project_scrum_workspace"),
    path("projects/<int:pk>/kanban/",
         _meth_views.ProjectKanbanWorkspaceView.as_view(),
         name="project_kanban_workspace"),
    path("projects/<int:pk>/waterfall/",
         _meth_views.ProjectWaterfallWorkspaceView.as_view(),
         name="project_waterfall_workspace"),

    # Copilote IA conversationnel
    path("projects/<int:pk>/copilot/chat/",
         _meth_views.ProjectCopilotAPIView.as_view(),
         name="project_copilot_chat"),
    path("projects/<int:pk>/copilot/logs/",
         _meth_views.ProjectCopilotLogView.as_view(),
         name="project_copilot_logs"),

    # PR-INV-AJAX — Édition AJAX des lignes de facture (sans reload)
    path("billing/invoices/<int:pk>/lines.json",
         _inv_ajax.InvoiceLinesView.as_view(),
         name="invoice_lines_ajax"),
    path("billing/lines/<int:pk>.json",
         _inv_ajax.InvoiceLineDetailView.as_view(),
         name="invoice_line_detail_ajax"),
    path("billing/invoices/<int:pk>/lines/reorder.json",
         _inv_ajax.InvoiceLinesReorderView.as_view(),
         name="invoice_lines_reorder_ajax"),
    path("billing/invoices/<int:pk>/totals.json",
         _inv_ajax.InvoiceTotalsView.as_view(),
         name="invoice_totals_ajax"),

    # Admin méthodologies custom
    path("admin/methodologies/",
         _meth_admin.MethodologyListView.as_view(),
         name="methodology_admin_list"),
    path("admin/methodologies/create/",
         _meth_admin.MethodologyCreateView.as_view(),
         name="methodology_admin_create"),
    path("admin/methodologies/<int:pk>/",
         _meth_admin.MethodologyDetailView.as_view(),
         name="methodology_admin_detail"),
    path("admin/methodologies/<int:pk>/update/",
         _meth_admin.MethodologyUpdateView.as_view(),
         name="methodology_admin_update"),
    path("admin/methodologies/<int:pk>/delete/",
         _meth_admin.MethodologyDeleteView.as_view(),
         name="methodology_admin_delete"),
    path("admin/methodologies/<int:pk>/statuses/add/",
         _meth_admin.MethodologyAddStatusView.as_view(),
         name="methodology_admin_add_status"),
    path("admin/methodologies/<int:pk>/roles/add/",
         _meth_admin.MethodologyAddRoleView.as_view(),
         name="methodology_admin_add_role"),
    path("admin/methodologies/<int:pk>/kpis/add/",
         _meth_admin.MethodologyAddKPIView.as_view(),
         name="methodology_admin_add_kpi"),
]

# ── Servir les fichiers MEDIA (uploads : logos, avatars, factures PDF…) ──
# WhiteNoise sert déjà les statiques en prod et en dev (efficace, avec cache
# busting). Pour les MEDIA, en l'absence d'un nginx ou d'un bucket S3, on
# expose la route MEDIA via `static()` quel que soit DEBUG.
# Si plus tard vous passez à S3/Cloudfront, retirez ces lignes.


# ─────────────────────────────────────────────────────────────────────────
# Pages d'erreur premium (404, 403, 500, 400) — utilisées automatiquement
# par Django en DEBUG=False. En DEBUG=True, on expose en plus
# `/preview/error/<code>/` pour pouvoir les vérifier en local.
# ─────────────────────────────────────────────────────────────────────────
handler400 = "django.views.defaults.bad_request"
handler403 = "django.views.defaults.permission_denied"
handler404 = "django.views.defaults.page_not_found"
handler500 = "django.views.defaults.server_error"

if settings.DEBUG:
    from django.shortcuts import render as _render
    from django.http import Http404 as _Http404
    from django.core.exceptions import PermissionDenied as _PermDenied


    def _preview_error(request, code):
        code = str(code)
        if code == "404":
            return _render(request, "404.html", status=404)
        if code == "403":
            return _render(request, "403.html", status=403)
        if code == "500":
            return _render(request, "500.html", status=500)
        if code == "400":
            return _render(request, "400.html", status=400)
        raise _Http404("Code d'erreur inconnu (utilisez 400, 403, 404 ou 500).")


    urlpatterns += [
        path("preview/error/<str:code>/", _preview_error, name="preview_error"),
    ]

# Frontend React (coexistence avec l'ancien frontend) — voir MIGRATION_REACT.md.
from project.views_spa import spa_index  # noqa: E402

urlpatterns += [re_path(r"^app(?:/(?P<path>.*))?$", spa_index, name="react_app")]

# SECURITY — MEDIA servis uniquement après contrôle d'accès (workspace).
from project.views_media import protected_media  # noqa: E402

urlpatterns += [
    re_path(r"^%s(?P<path>.*)$" % settings.MEDIA_URL.lstrip("/"), protected_media, name="protected_media"),
]

if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
