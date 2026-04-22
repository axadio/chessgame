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
]

# Debug rejimida statik va media fayllarni ko'rsatish
if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATICFILES_DIRS[0])
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)