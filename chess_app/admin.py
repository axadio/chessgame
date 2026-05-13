from django.contrib import admin
from .models import User, Game, Message, Desk, Friendship, MatchmakingQueue, MultiplayerGame


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ('username', 'rating', 'joinedtime', 'lastonline')
    list_filter = ('rating', 'joinedtime')
    search_fields = ('username',)


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ('user', 'time', 'text')
    list_filter = ('time', 'user')
    search_fields = ('user__username', 'text')


@admin.register(Desk)
class DeskAdmin(admin.ModelAdmin):
    list_display = ('game', 'movefrom', 'moveto', 'movetime')
    list_filter = ('movetime', 'game')
    search_fields = ('movefrom', 'moveto')


@admin.register(Friendship)
class FriendshipAdmin(admin.ModelAdmin):
    list_display = ('user', 'friend', 'created_at')
    list_filter = ('created_at',)
    search_fields = ('user__username', 'friend__username')


@admin.register(MatchmakingQueue)
class MatchmakingQueueAdmin(admin.ModelAdmin):
    list_display = ('user', 'mode', 'time_control_seconds', 'target_friend', 'status', 'matched_game', 'updated_at')
    list_filter = ('mode', 'status', 'time_control_seconds')
    search_fields = ('user__username', 'target_friend__username')


@admin.register(MultiplayerGame)
class MultiplayerGameAdmin(admin.ModelAdmin):
    list_display = ('game', 'is_rated', 'time_control_seconds', 'status', 'turn', 'updated_at')
    list_filter = ('is_rated', 'status', 'time_control_seconds')
