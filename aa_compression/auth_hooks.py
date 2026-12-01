from allianceauth import hooks
from allianceauth.services.hooks import MenuItemHook, UrlHook

from . import urls


class CompressionMenuItem(MenuItemHook):
    def __init__(self):
        MenuItemHook.__init__(
            self,
            "Compression Planner",
            "fa-solid fa-cubes",
            "aa_compression:index",
            navactive=["aa_compression:"],
        )

    def render(self, request):
        if request.user.has_perm("aa_compression.basic_access"):
            return MenuItemHook.render(self, request)
        return ""


@hooks.register("menu_item_hook")
def register_menu():
    return CompressionMenuItem()


@hooks.register("url_hook")
def register_urls():
    return UrlHook(urls, "aa_compression", r"^compression/")
