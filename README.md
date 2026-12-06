# secdevops-deploiement

État voulu des environnements de DwaDispo (GitOps). Argo CD lit ce dépôt et applique son contenu au cluster Kubernetes (k3s).

## Structure

| Chemin | Contenu |
|---|---|
| `staging/` | manifestes Kubernetes du staging (Kustomize) |
| `staging/kustomization.yaml` | liste des ressources et **version déployée** : le sha du commit de `develop` pour chaque image |
| `argocd/staging.yaml` | application Argo CD : synchronisation automatique, suppression des ressources retirées (`prune`), correction des écarts (`selfHeal`) |

## Déployer une version

La CI du dépôt `secdevops` met à jour `newTag` dans `staging/kustomization.yaml` après chaque publication d'images depuis `develop`. Argo CD détecte le commit et déploie la nouvelle version, service par service, sans interruption.

## Revenir en arrière

```bash
git revert <commit de la version fautive>
git push
```

Argo CD redéploie la version précédente.

## Secrets

Aucun secret dans ce dépôt. Le Secret `dwadispo-secrets` est créé directement sur le cluster :
`db-user`, `db-password`, `jwt-secret`, `internal-api-token`, `prescription-image-key`, `gemini-api-key` (facultatif).
