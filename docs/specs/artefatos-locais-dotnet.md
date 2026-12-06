# Artefatos locais do .NET
A compilação Release deve deixar binários e metadados intermediários fora do Git.
- Após compilar, git check-ignore deve reconhecer bin/ e obj/ do projeto.
- Código, cenários JSON e documentação devem continuar visíveis ao Git.
- Build, testes internos e comandos da CLI devem continuar funcionando.
