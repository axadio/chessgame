from django.contrib import admin
from django.urls import path
from chess_app import views
# MANA BU IKKI QATORNI QO'SHISH SHART:
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('', views.main_game, name='welcome'),
    path('login/', views.login_view, name='login'),
    path('register/', views.register_view, name='register'),
    path('logout/', views.logout_view, name='logout'),
    path('game/', views.main_game, name='main_game'),
    path('game/play/', views.play, name='play'),
    path('game/multiplayer/', views.multiplayer, name='multiplayer'),
    path('game/friends/', views.friends, name='friends'),
    path('game/multiplayer/add-friend/', views.add_friend, name='add_friend'),
    path('game/multiplayer/friend-request/<int:message_id>/respond/', views.respond_friend_request, name='respond_friend_request'),
    path('game/multiplayer/message/', views.send_friend_message, name='send_friend_message'),
    path('api/chat/<int:friend_id>/', views.get_chat_messages, name='get_chat_messages'),
    path('game/multiplayer/challenge/', views.send_friend_challenge, name='send_friend_challenge'),
    path('game/multiplayer/challenge/<int:challenge_id>/respond/', views.respond_friend_challenge, name='respond_friend_challenge'),
    path('game/multiplayer/matchmaking/join/', views.matchmaking_join, name='matchmaking_join'),
    path('game/multiplayer/matchmaking/cancel/', views.matchmaking_cancel, name='matchmaking_cancel'),
    path('game/multiplayer/matchmaking/status/', views.matchmaking_status, name='matchmaking_status'),
    path('game/multiplayer/<int:game_id>/', views.multiplayer_game, name='multiplayer_game'),
    path('game/multiplayer/<int:game_id>/state/', views.multiplayer_state, name='multiplayer_state'),
    path('game/multiplayer/<int:game_id>/move/', views.multiplayer_move, name='multiplayer_move'),
    path('game/multiplayer/<int:game_id>/action/', views.multiplayer_action, name='multiplayer_action'),
    path('game/multiplayer/<int:game_id>/draw-response/', views.multiplayer_draw_response, name='multiplayer_draw_response'),
    path('play-with-ai/', views.play_with_ai, name='play_with_ai'),
    path('game/ai-move/', views.ai_move, name='ai_move'),
    path('game/messages/', views.messages, name='messages'),
    path('game/result/', views.game_result, name='game_result'),
    path('game/save-move/', views.save_move, name='save_move'),
    path('game/download-desk/', views.download_desk, name='download_desk'),
    path('game/clear-desk/', views.clear_desk, name='clear_desk'),
    path('game/profile/', views.profile, name='profile'),
    path('game/settings/', views.settings, name='settings'),
    path('donate/', views.donate, name='donate'),
    path('game/multiplayer/<int:game_id>/message/', views.send_game_message, name='send_game_message'),
    path('api/analyze-move/', views.analyze_move, name='analyze_move'),
    path('analyze/', views.analyze_game, name='analyze_game'),
    path('details/', views.details, name='details'),
]

# Debug rejimida statik va media fayllarni ko'rsatish
if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATICFILES_DIRS[0])
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
