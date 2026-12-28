# Galère

[English](README.md) · **Français** · [Русский](README.ru.md)

**Une équipe de développement logiciel autonome pour [Hermes Agent](https://github.com/NousResearch/hermes-agent).**

Vous fixez les objectifs du projet. Galère planifie le travail, répartit les tâches et veille à ce que chaque modification fasse l’objet d’une revue indépendante. Vous décidez quelles modifications intégrer.

[Site du projet](https://milyin.github.io/hermes-galere/) · [Documentation](https://milyin.github.io/hermes-galere/docs/) · [Guide d’installation](docs/SETUP.md) · [Première tâche](docs/FIRST-ISSUE.md) · [Vérifications et limites](docs/VERIFICATION.md) (en anglais)

Les profils Hermes appelés [Staff](docs/TEAM.md#staff) organisent le travail. Les [Workers](docs/TEAM.md#workers) utilisent Codex ou GitHub Copilot pour modifier le code et vérifier les changements. Vous donnez votre accord avec votre compte GitHub personnel.

Pour une tâche ponctuelle, `hermes galere-local --list` affiche les modèles Ollama installés. Après avoir activé Galère, essayez `hermes galere-local "Liste les tests en échec. Export a échoué. Connexion a réussi."`. Choisissez **Ollama** dans **Workflow → Team** pour un Worker de projet. Les autres agents gardent leur propre fournisseur.

## Installation

La version 0.9.0 utilise le gestionnaire de plugins et l’interface web d’Hermes. Prévoyez Hermes 1.0.5 ou une version ultérieure, Git, GitHub CLI (`gh`) et au moins un outil parmi Codex CLI, GitHub Copilot CLI et [Ollama en local](docs/SETUP.md#how-ollama-runs). Les essais ont été effectués sous Linux avec WSL2. La vérification sous macOS reste à faire. La publication au catalogue de Nous Research dépend d’une revue distincte.

Avec le profil par défaut d’Hermes, installez Galère directement depuis GitHub et ouvrez l’interface web.

```sh
hermes plugins install milyin/hermes-galere --enable
hermes webapp
```

Ouvrez **Galère** dans l’interface web. Si Galère n’apparaît pas dans la barre latérale, activez **Hermes Market → Galère → Desktop**. Ce réglage s’applique aussi au navigateur.

**Galère est déjà installée ?** Dans le profil par défaut, lancez `hermes plugins update galere`, rechargez la page de Galère puis lancez `hermes galere-check`. Si le tableau reste vide ou si Hermes signale une commande inconnue, consultez le [guide de vérification des mises à jour](docs/SETUP.md#verify-an-update).

1. Consultez le tableau [Prerequisites](docs/SETUP.md#prerequisites). Vérifiez Git et `gh`. Installez un modèle avec [Ollama](docs/SETUP.md#how-ollama-runs) ou connectez-vous à [Codex](docs/SETUP.md#how-codex-runs), à [Copilot](docs/SETUP.md#how-copilot-runs) ou aux deux avec le compte qui exécute Hermes. Relancez la vérification avec **Check again**.
2. Choisissez **Set up GitHub App**. L’application publie au nom du robot et vous approuvez avec votre compte personnel. Utilisez le [formulaire GitHub prérempli](docs/SETUP.md#register-the-bot) ou une application existante. Saisissez son numéro **App ID** et installez-la sur le dépôt.
3. Cliquez sur **Import .pem** pour enregistrer la clé privée dans Hermes, puis sur **Check App**. Vous pouvez aussi [importer la clé depuis un terminal](docs/SETUP.md#import-from-a-terminal-instead). Si une application est déjà prête, passez à l’étape suivante.
4. Préparez deux étiquettes dans chaque dépôt GitHub, une pour la sélection des tickets, par exemple `galere`, et l’étiquette obligatoire `umbrella`. Choisissez **Connect a project**. Indiquez l’URL du dépôt, votre identifiant GitHub, la branche cible et l’étiquette des tickets à traiter. Sélectionnez l’application, puis **Verify access → Create project → Keep paused**.
5. Vérifiez l’équipe, les tâches planifiées et les tickets portant l’étiquette. Pour démarrer, ouvrez **Overview → Start automation** et [suivez une première modification simple](docs/SETUP.md#5-follow-the-first-delivery). Consultez **Logs** pour [suivre les opérations](docs/SCHEDULES.md#diagnostic-log).

Pour un objectif à long terme, appliquez les deux étiquettes au [ticket de suivi](docs/CARDS.md#umbrella-issues). Dans **Overview → Project direction**, consultez les priorités et le plan de l’Architecte. Le plan est réévalué chaque jour et en fonction des résultats. Une fois les sous-tâches terminées, l’Architecte vérifie si l’objectif est atteint. Le relecteur vérifie à son tour le résultat d’ensemble avant que vous décidiez de la clôture. Pour une tâche ordinaire, seule l’étiquette de sélection est nécessaire.

Dans [**Workflow**](docs/PIPELINES.md), ouvrez [**Operations**](docs/PIPELINES.md#edit-a-worker-step) pour choisir un agent, rédiger ses instructions et préciser les réponses possibles. Dans le sous-onglet **Pipelines**, choisissez la suite à donner à chaque réponse. Galère propose trois parcours `develop` pour les livraisons, `report` pour les études et `umbrella` pour les objectifs. Vous pouvez aussi [ajouter une étape de test](docs/PIPELINES.md#add-a-testing-step) pour certains changements et simuler une réponse sans lancer d’agent.

Dans **Workflow → workflow.yaml**, retrouvez l’équipe, les opérations, les parcours et les tâches planifiées. Vous pouvez réutiliser ce fichier dans un autre projet. **Projects → nom du projet → Settings → project.yaml** contient les dépôts, les identités et les limites propres au projet. Les [éditeurs visuels et YAML](docs/CONFIGURATION.md) modifient les mêmes fichiers. **Stats → Runs and skips** indique les tâches exécutées ou ignorées.

Dans [**Forum**](docs/FORUM.md), posez une question sur une carte ou répondez au gestionnaire GitHub. Mentionnez `@Technician` pour signaler une tâche bloquée. **Stats** affiche la chronologie et les ressources utilisées. Les livraisons restent à approuver sur GitHub.

Si le Développeur remet un rapport sans pull request, l’Architecte l’examine et propose la suite à donner dans le ticket d’origine. [Répondez dans ce ticket](docs/CARDS.md#decide-what-to-do-with-a-report) pour demander des modifications ou approuver le plan. Après votre accord, l’Architecte consigne la décision dans les tickets de suivi concernés et clôt l’étude.

## Du ticket à la pull request

Vous ouvrez un ticket sur GitHub et lui ajoutez l’étiquette de votre installation de Galère.

> Si je me trompe en saisissant le nom du modèle pendant l’installation, j’aimerais pouvoir le corriger sans perdre mes réponses précédentes.

1. **Le gestionnaire GitHub** crée une fiche liée au ticket. Galère lance le processus prévu pour le projet dès que les conditions de démarrage sont réunies.
2. **Le développeur** reproduit le problème, corrige le programme d’installation et ouvre une pull request avec les résultats des tests.
3. **Le relecteur** teste la révision proposée. Il saisit un nom incorrect, le corrige et vérifie que les réponses précédentes ont bien été conservées. Si le test échoue, la fiche revient au développeur.
4. Vous approuvez la modification. **Le gestionnaire GitHub** enregistre votre accord et **la [file de fusion](docs/CARDS.md#merge-queues)** intègre le correctif sans appel à un modèle dès que les dépendances le permettent.

Si une exécution se bloque, **le technicien** tente de la relancer et peut faire appel au **service de réparation**. Les décisions qui vous reviennent apparaissent dans l’interface web d’Hermes.

[Aperçu de l’interface](docs/CATALOG.md#webapp-gallery) avec un projet de démonstration.

## Ce que vous autorisez

Galère reprend le processus de [Hermes Kanban Workflow](https://github.com/milyin/hermes-kanban-workflow) avec son propre gestionnaire de fiches. Les profils Hermes administrent le travail. Les agents chargés du projet reçoivent des liens et utilisent directement Git et `gh`. Les spécifications et les discussions techniques restent dans les sources liées.

Vous pouvez confier le développement à Codex et la revue à Copilot sur un même projet. Dans **Workflow → Team**, modifiez le **Reviewer**, choisissez **Copilot** dans **Harness**, puis **Load Copilot models**. Sélectionnez le modèle et le niveau de raisonnement. Cliquez sur **Apply to draft**, puis **Save changes**. Les fiches déjà en cours conservent leurs réglages.

Pour [reprendre la conversation avec l’agent dans son terminal](docs/CARDS.md#connect-in-a-terminal), ouvrez la fiche dans **Cards**. Dans **Sessions and runs ↓**, cliquez sur **Copy command** à côté de l’agent. Exécutez la commande sur la machine qui héberge Hermes. Quand vous quittez le programme, la fiche reste en pause jusqu’à ce que vous cliquiez sur **Return to workflow**.

**Stats** affiche les interventions par fiche et par tâche planifiée, ainsi que l’utilisation des ressources.

- Le démarrage crée des profils Hermes, installe une tâche cron dans Hermes et lance des processus pour chaque intervention. Le travail continue après la fermeture du navigateur. Les appels aux modèles peuvent être facturés.
- Galère lance [Codex](docs/SETUP.md#how-codex-runs) et [Copilot](docs/SETUP.md#how-copilot-runs) avec tous les droits du compte qui exécute Hermes sur les fichiers et le réseau. Les commandes s’exécutent sans demande de confirmation. Galère préserve vos réglages personnels. Limitez l’accès aux dépôts de confiance. Les agents peuvent publier des tickets, des commentaires, des revues, des commits et des pull requests, puis intégrer et clore les travaux approuvés.
- Hermes conserve la clé importée dans les secrets du profil par défaut. Galère n’enregistre jamais le chemin du fichier. Galère utilise des jetons temporaires limités aux dépôts concernés. Hermes et les outils choisis contactent les fournisseurs de modèles configurés.
- Galère lit la configuration des profils via Hermes, vérifie les ressources et les processus et conserve l’historique et les journaux en local. Le [répertoire temporaire du projet](docs/CONFIGURATION.md#project-scratch-directory) contient un répertoire par fiche, avec les copies locales des dépôts de chaque agent. Le service de réparation peut installer automatiquement les correctifs de Galère testés dans une copie distincte. Il les réévalue après chaque mise à jour. Leur publication sur GitHub demande votre confirmation. La configuration du projet et la mémoire des agents de développement sont versionnées dans Git. La synchronisation facultative envoie ces données au dépôt choisi et intègre les modifications de sa branche de référence. Utilisez un dépôt privé de confiance. Galère ne transmet aucune télémétrie.

[Conception](DESIGN.md) · [Tests](docs/TESTING.md) · [Référence de configuration](docs/CONFIGURATION.md) (en anglais)

## Pourquoi « Galère » ?

Une galère, c’est un navire à rames. Et quand il faut recommencer toute une installation pour une faute de frappe, on s’exclame volontiers « Quelle galère ! ». Chez les développeurs russophones, « галера » est un surnom ironique donné aux sociétés de sous-traitance informatique.

*Laissez Galère gérer.*
