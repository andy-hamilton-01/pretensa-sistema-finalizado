from django.contrib.auth import views as auth_views
from django.core.paginator import Paginator
from django.shortcuts import render

from . import roles as R
from .models import Auditoria


class Login(auth_views.LoginView):
    template_name = "cuentas/login.html"
    redirect_authenticated_user = True


@R.rol_requerido(R.ADMIN)
def auditoria(request):
    qs = Auditoria.objects.select_related("usuario")
    modelo = request.GET.get("modelo")
    if modelo:
        qs = qs.filter(modelo__icontains=modelo)
    pagina = Paginator(qs, 50).get_page(request.GET.get("page"))
    return render(request, "cuentas/auditoria.html", {"pagina": pagina, "modelo": modelo or ""})
