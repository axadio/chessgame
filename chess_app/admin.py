from django.contrib import admin
from .models import User, Game, Message, Desk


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
